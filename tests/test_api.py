"""
Integration tests for ServerVista's Flask API, SQLite connection lifecycle,
stale detection, retention cleanup, and collector duplication prevention.
"""

import socket
import sqlite3
import pytest

import app as app_module
import database
from app import collect_and_store_reading, create_app
from database import get_history_readings, insert_reading, prune_old_readings, utc_ago_iso


@pytest.fixture()
def db_path(tmp_path):
    return tmp_path / "test_servervista.db"


@pytest.fixture()
def client(db_path):
    app = create_app({"DATABASE": db_path, "ENABLE_COLLECTOR_THREAD": False})
    return app.test_client()


def _sample_reading(cpu=20.0):
    return {
        "hostname": socket.gethostname(),
        "cpu_percent": cpu,
        "ram_percent": 52.0,
        "ram_used_bytes": 8_000_000_000,
        "ram_total_bytes": 16_000_000_000,
        "disk_percent": 44.0,
        "disk_used_bytes": 220_000_000_000,
        "disk_total_bytes": 500_000_000_000,
        "uptime_seconds": 3600,
        "response_time_ms": 1.1,
    }


def test_dashboard_and_health_endpoints(client):
    res = client.get("/")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "ServerVista" in html
    assert socket.gethostname() in html

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.get_json()["status"] == "ok"


def test_system_and_metrics_endpoints(client):
    sys_res = client.get("/api/system")
    assert sys_res.status_code == 200
    assert sys_res.get_json()["hostname"] == socket.gethostname()

    metrics_res = client.get("/api/metrics")
    assert metrics_res.status_code == 200
    payload = metrics_res.get_json()
    assert payload["is_stale"] is False
    assert payload["status"] == "live"
    assert payload["reading"]["hostname"] == socket.gethostname()


def test_stale_reading_detection(db_path):
    app = create_app({
        "DATABASE": db_path,
        "ENABLE_COLLECTOR_THREAD": False,
        "STALE_AFTER_SECONDS": 15,
    })
    # Replace/append a reading dated 5 minutes ago? Insert newer-timestamped?
    # Since get_latest_reading orders by timestamp DESC, clear table first to simulate stopped collector.
    with database.get_connection(db_path) as conn:
        conn.execute("DELETE FROM system_readings;")
        conn.commit()
    insert_reading(_sample_reading(), timestamp=utc_ago_iso(5), db_path=db_path)

    c = app.test_client()
    data = c.get("/api/metrics").get_json()
    assert data["is_stale"] is True
    assert data["status"] == "stale"
    assert data["age_seconds"] >= 250


def test_history_filtering_ordering_and_downsampling(client, db_path):
    insert_reading(_sample_reading(15.0), timestamp=utc_ago_iso(30), db_path=db_path)
    insert_reading(_sample_reading(25.0), timestamp=utc_ago_iso(120), db_path=db_path)

    r15 = client.get("/api/history?range=15m").get_json()["readings"]
    r1h = client.get("/api/history?range=1h").get_json()["readings"]
    r24h = client.get("/api/history?range=24h").get_json()["readings"]

    assert len(r15) < len(r1h) < len(r24h)
    timestamps = [r["timestamp"] for r in r24h]
    assert timestamps == sorted(timestamps)

    assert client.get("/api/history?range=invalid").status_code == 400
    assert client.get("/api/history/export?range=invalid").status_code == 400

    # Verify SQL downsampling caps at max_points while preserving endpoints.
    for i in range(50):
        insert_reading(_sample_reading(float(i)), timestamp=utc_ago_iso(10), db_path=db_path)
    sampled = get_history_readings(utc_ago_iso(60), max_points=10, db_path=db_path)
    assert len(sampled) <= 10
    assert [r["timestamp"] for r in sampled] == sorted(r["timestamp"] for r in sampled)


def test_retention_cleanup(db_path):
    database.init_db(db_path)
    insert_reading(_sample_reading(), timestamp=utc_ago_iso(26 * 60), db_path=db_path)
    insert_reading(_sample_reading(), timestamp=utc_ago_iso(10), db_path=db_path)

    removed = prune_old_readings(retention_hours=24, db_path=db_path)
    assert removed == 1
    remaining = get_history_readings(utc_ago_iso(48 * 60), db_path=db_path)
    assert len(remaining) == 1


def test_explicit_sqlite_connection_cleanup(monkeypatch, db_path):
    open_count = 0
    close_count = 0
    real_connect = sqlite3.connect

    class TrackedConnection:
        def __init__(self, conn):
            object.__setattr__(self, "_conn", conn)

        def __getattr__(self, name):
            return getattr(self._conn, name)

        def __setattr__(self, name, value):
            setattr(self._conn, name, value)

        def __enter__(self):
            return self._conn.__enter__()

        def __exit__(self, exc_type, exc_val, exc_tb):
            return self._conn.__exit__(exc_type, exc_val, exc_tb)

        def close(self):
            nonlocal close_count
            close_count += 1
            return self._conn.close()

    def tracked_connect(*args, **kwargs):
        nonlocal open_count
        open_count += 1
        return TrackedConnection(real_connect(*args, **kwargs))

    monkeypatch.setattr(database.sqlite3, "connect", tracked_connect)

    database.init_db(db_path)
    for _ in range(50):
        insert_reading(_sample_reading(), db_path=db_path)
        database.get_latest_reading(db_path=db_path)
        get_history_readings(utc_ago_iso(15), db_path=db_path)
    prune_old_readings(retention_hours=24, db_path=db_path)

    assert open_count > 100
    assert close_count == open_count


def test_repeated_polling_and_persistence(db_path):
    app1 = create_app({"DATABASE": db_path, "ENABLE_COLLECTOR_THREAD": False})
    collect_and_store_reading(app1)
    c1 = app1.test_client()
    for _ in range(10):
        assert c1.get("/api/metrics").status_code == 200
        assert c1.get("/api/history?range=15m").status_code == 200

    app2 = create_app({"DATABASE": db_path, "ENABLE_COLLECTOR_THREAD": False})
    c2 = app2.test_client()
    assert len(c2.get("/api/history?range=15m").get_json()["readings"]) >= 2

    csv_res = c2.get("/api/history/export?range=15m")
    assert csv_res.status_code == 200
    assert csv_res.mimetype == "text/csv"


def test_duplicate_collector_prevention_and_reloader_guard(monkeypatch, db_path):
    # 1. In DEBUG mode without WERKZEUG_RUN_MAIN, collector must NOT start (reloader parent).
    monkeypatch.delenv("WERKZEUG_RUN_MAIN", raising=False)
    app_parent = create_app({"DATABASE": db_path, "DEBUG": True, "ENABLE_COLLECTOR_THREAD": True})
    assert not app_parent.extensions["collector"].is_running()

    # 2. Repeated create_app() calls stop any previous active collector.
    app1 = create_app({"DATABASE": db_path, "DEBUG": False, "ENABLE_COLLECTOR_THREAD": True, "COLLECTION_INTERVAL": 0.2})
    c1 = app1.extensions["collector"]
    assert c1.is_running()

    app2 = create_app({"DATABASE": db_path, "DEBUG": False, "ENABLE_COLLECTOR_THREAD": True, "COLLECTION_INTERVAL": 0.2})
    c2 = app2.extensions["collector"]
    assert c2.is_running()
    assert not c1.is_running()
    c2.stop()


def test_invalid_configuration_rejected(db_path):
    with pytest.raises(ValueError):
        create_app({"DATABASE": db_path, "ENABLE_COLLECTOR_THREAD": False, "COLLECTION_INTERVAL": -5})
    with pytest.raises(ValueError):
        create_app({"DATABASE": db_path, "ENABLE_COLLECTOR_THREAD": False, "RETENTION_HOURS": 0})
    with pytest.raises(ValueError):
        create_app({"DATABASE": db_path, "ENABLE_COLLECTOR_THREAD": False, "PRUNE_EVERY_N_TICKS": True})
