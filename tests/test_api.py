"""
Integration tests for ServerVista's Flask API and SQLite persistence.
"""

import socket
import pytest

from app import collect_and_store_reading, create_app
from database import insert_reading, utc_ago_iso


@pytest.fixture()
def db_path(tmp_path):
    return tmp_path / "test_servervista.db"


@pytest.fixture()
def client(db_path):
    app = create_app({"DATABASE": db_path, "ENABLE_COLLECTOR_THREAD": False})
    return app.test_client()


def test_dashboard_loads_with_real_hostname(client):
    res = client.get("/")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "ServerVista" in html
    assert socket.gethostname() in html
    assert "web-prod-01" not in html


def test_system_endpoint(client):
    res = client.get("/api/system")
    assert res.status_code == 200
    data = res.get_json()
    assert data["hostname"] == socket.gethostname()
    assert "os" in data
    assert "disk_mount" in data


def test_metrics_endpoint_returns_real_reading(client):
    res = client.get("/api/metrics")
    assert res.status_code == 200
    data = res.get_json()
    reading = data["reading"]
    assert reading["hostname"] == socket.gethostname()
    assert 0.0 <= reading["cpu_percent"] <= 100.0
    assert 0.0 <= reading["ram_percent"] <= 100.0
    assert 0.0 <= reading["disk_percent"] <= 100.0
    assert reading["uptime_seconds"] >= 0
    assert reading["response_time_ms"] >= 0.0


def test_history_filtering_and_invalid_range(client, db_path):
    sample = {
        "hostname": socket.gethostname(),
        "cpu_percent": 18.5,
        "ram_percent": 52.0,
        "ram_used_bytes": 8_000_000_000,
        "ram_total_bytes": 16_000_000_000,
        "disk_percent": 44.0,
        "disk_used_bytes": 220_000_000_000,
        "disk_total_bytes": 500_000_000_000,
        "uptime_seconds": 3600,
        "response_time_ms": 1.1,
    }
    insert_reading(sample, timestamp=utc_ago_iso(30), db_path=db_path)
    insert_reading(sample, timestamp=utc_ago_iso(120), db_path=db_path)

    r15 = client.get("/api/history?range=15m").get_json()["readings"]
    r1h = client.get("/api/history?range=1h").get_json()["readings"]
    r24h = client.get("/api/history?range=24h").get_json()["readings"]

    assert len(r15) < len(r1h) < len(r24h)
    timestamps = [r["timestamp"] for r in r24h]
    assert timestamps == sorted(timestamps)

    assert client.get("/api/history?range=invalid").status_code == 400


def test_database_persistence_across_app_restarts(db_path):
    app1 = create_app({"DATABASE": db_path, "ENABLE_COLLECTOR_THREAD": False})
    collect_and_store_reading(app1)

    app2 = create_app({"DATABASE": db_path, "ENABLE_COLLECTOR_THREAD": False})
    c2 = app2.test_client()
    history = c2.get("/api/history?range=15m").get_json()["readings"]
    assert len(history) >= 2
