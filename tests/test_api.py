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
    c = app.test_client()
    c.post("/api/privacy/consent", json={"consent": "allowed"})
    return c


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

    ready = client.get("/api/ready")
    assert ready.status_code == 200
    assert ready.get_json()["status"] == "ready"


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
    c = app.test_client()
    c.post("/api/privacy/consent", json={"consent": "allowed"})
    with database.get_connection(db_path) as conn:
        conn.execute("DELETE FROM system_readings;")
        conn.commit()
    insert_reading(_sample_reading(), timestamp=utc_ago_iso(5), db_path=db_path)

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
    c1 = app1.test_client()
    c1.post("/api/privacy/consent", json={"consent": "allowed"})
    collect_and_store_reading(app1)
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
    # Grant consent first so collector is allowed to start when enabled.
    database.init_db(db_path)
    database.update_privacy_settings(consent_status="allowed", monitoring_paused=False, db_path=db_path)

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


@pytest.mark.parametrize("count,limit", [(1, 1), (10, 1), (10, 2), (11, 10), (100, 17), (51, 50)])
def test_sampling_preserves_endpoints_and_limit(db_path, count, limit):
    database.init_db(db_path)
    for i in range(count):
        insert_reading(_sample_reading(float(i)), timestamp=utc_ago_iso(1), db_path=db_path)
    rows = get_history_readings(utc_ago_iso(5), max_points=limit, db_path=db_path)
    assert len(rows) == min(count, limit)
    assert rows[-1]["cpu_percent"] == count - 1
    if limit >= 2 or count == 1:
        assert rows[0]["cpu_percent"] == 0


@pytest.mark.parametrize("value", [float("nan"), float("inf"), True, 0])
def test_nonfinite_configuration_rejected(db_path, value):
    with pytest.raises(ValueError):
        create_app({"DATABASE": db_path, "ENABLE_COLLECTOR_THREAD": False,
                    "COLLECTION_INTERVAL": value})


def test_csv_exports_all_readings(client, db_path):
    import csv
    import io

    for i in range(200):
        insert_reading(_sample_reading(float(i)), timestamp=utc_ago_iso(1), db_path=db_path)
    response = client.get("/api/history/export?range=15m")
    rows = list(csv.reader(io.StringIO(response.get_data(as_text=True))))
    assert len(rows) == 202  # Header, startup reading, and 200 inserted readings.


def test_readiness_reports_stale_data(db_path):
    app = create_app({"DATABASE": db_path, "ENABLE_COLLECTOR_THREAD": False})
    client = app.test_client()
    client.post("/api/privacy/consent", json={"consent": "allowed"})
    assert client.get("/api/ready").status_code == 200
    with database.get_connection(db_path) as conn:
        conn.execute("DELETE FROM system_readings")
        conn.commit()
    insert_reading(_sample_reading(), timestamp=utc_ago_iso(60), db_path=db_path)
    response = client.get("/api/ready")
    assert response.status_code == 503
    assert response.get_json()["reason"] == "stale_or_future_reading"


def test_legacy_database_migration_preserves_readings(db_path):
    from contextlib import closing

    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute("""CREATE TABLE system_readings (
            id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT NOT NULL,
            hostname TEXT NOT NULL, cpu_percent REAL, ram_percent REAL,
            ram_used_bytes INTEGER, ram_total_bytes INTEGER, disk_percent REAL,
            disk_used_bytes INTEGER, disk_total_bytes INTEGER, uptime_seconds INTEGER,
            response_time_ms REAL)""")
        conn.execute("INSERT INTO system_readings (timestamp, hostname) VALUES (?, ?)",
                     (utc_ago_iso(1), "legacy"))
        conn.commit()
    database.init_db(db_path)
    old = database.get_latest_reading(db_path)
    assert old["hostname"] == "legacy"
    assert old["ram_available_bytes"] is None
    reading = dict(_sample_reading(), ram_available_bytes=4_000_000_000)
    assert insert_reading(reading, db_path=db_path)["ram_available_bytes"] == 4_000_000_000



def test_first_launch_without_consent_collects_nothing(db_path):
    app = create_app({"DATABASE": db_path, "ENABLE_COLLECTOR_THREAD": True, "COLLECTION_INTERVAL": 0.1})
    c = app.test_client()

    assert not app.extensions["collector"].is_running()
    assert socket.gethostname() not in c.get("/").get_data(as_text=True)
    assert c.get("/api/system").status_code == 403
    assert c.get("/api/ready").status_code == 503
    metrics = c.get("/api/metrics").get_json()
    assert metrics["status"] == "consent_required"
    assert metrics["system"] is None
    assert metrics["reading"] is None
    assert get_history_readings(utc_ago_iso(60), db_path=db_path) == []


def test_allow_decline_pause_resume_and_persistence(db_path):
    app1 = create_app({"DATABASE": db_path, "ENABLE_COLLECTOR_THREAD": True, "COLLECTION_INTERVAL": 0.2})
    c1 = app1.test_client()

    res = c1.post("/api/privacy/consent", json={"consent": "allowed"})
    assert res.status_code == 200
    assert res.get_json()["consent_status"] == "allowed"
    assert app1.extensions["collector"].is_running()

    pause_res = c1.post("/api/privacy/pause")
    assert pause_res.status_code == 200
    assert pause_res.get_json()["monitoring_paused"] is True
    assert not app1.extensions["collector"].is_running()
    assert c1.get("/api/metrics").get_json()["status"] == "paused"

    resume_res = c1.post("/api/privacy/resume")
    assert resume_res.status_code == 200
    assert app1.extensions["collector"].is_running()
    app1.extensions["collector"].stop()

    app2 = create_app({"DATABASE": db_path, "ENABLE_COLLECTOR_THREAD": False})
    c2 = app2.test_client()
    assert c2.get("/api/privacy").get_json()["consent_status"] == "allowed"

    dec = c2.post("/api/privacy/consent", json={"consent": "declined"})
    assert dec.status_code == 200
    assert dec.get_json()["consent_status"] == "declined"
    assert c2.post("/api/privacy/resume").status_code == 403


def test_delete_all_history_and_all_unavailable_readiness(client, db_path):
    del_res = client.delete("/api/history")
    assert del_res.status_code == 200
    assert del_res.get_json()["deleted_count"] >= 1
    assert get_history_readings(utc_ago_iso(60), db_path=db_path) == []

    insert_reading({"hostname": socket.gethostname()}, db_path=db_path)
    ready_res = client.get("/api/ready")
    assert ready_res.status_code == 503
    assert ready_res.get_json()["reason"] == "all_metrics_unavailable"



def test_in_flight_collection_discarded_when_paused(monkeypatch, db_path):
    app = create_app({"DATABASE": db_path, "ENABLE_COLLECTOR_THREAD": False})
    c = app.test_client()
    c.post("/api/privacy/consent", json={"consent": "allowed"})
    c.delete("/api/history")

    def slow_collect_that_gets_paused(*args, **kwargs):
        c.post("/api/privacy/pause")
        return _sample_reading()

    monkeypatch.setattr(app_module, "collect_system_metrics", slow_collect_that_gets_paused)
    result = collect_and_store_reading(app)
    assert result is None
    assert get_history_readings(utc_ago_iso(60), db_path=db_path) == []


def test_retention_config_reflected_in_privacy_api(db_path):
    app = create_app({"DATABASE": db_path, "ENABLE_COLLECTOR_THREAD": False, "RETENTION_HOURS": 48})
    c = app.test_client()
    data = c.get("/api/privacy").get_json()
    assert data["retention_hours"] == 48
