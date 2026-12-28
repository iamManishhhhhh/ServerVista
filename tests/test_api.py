"""
Integration tests for ServerVista's Flask REST API and SQLite persistence.
"""

import pytest

from app import create_app, record_simulation_tick
from database import insert_reading, utc_ago_iso


@pytest.fixture()
def db_path(tmp_path):
    return tmp_path / "test_servervista.db"


@pytest.fixture()
def client(db_path):
    app = create_app({"DATABASE": db_path, "ENABLE_SIMULATOR_THREAD": False})
    return app.test_client()


def test_dashboard_page_loads(client):
    res = client.get("/")
    assert res.status_code == 200
    assert b"ServerVista" in res.data


def test_list_servers_and_scenarios(client):
    servers_res = client.get("/api/servers")
    assert servers_res.status_code == 200
    servers = servers_res.get_json()["servers"]
    assert len(servers) >= 3

    scenarios_res = client.get("/api/scenarios")
    assert scenarios_res.status_code == 200
    names = {s["name"] for s in scenarios_res.get_json()["scenarios"]}
    assert {"Normal", "High CPU", "Memory pressure", "Slow responses", "Recovery"} <= names


def test_missing_server_returns_404(client):
    assert client.get("/api/servers/999/metrics").status_code == 404
    assert client.get("/api/servers/999/history").status_code == 404
    assert client.post("/api/servers/999/scenario", json={"scenario": "Normal"}).status_code == 404
    assert client.post("/api/servers/999/restart").status_code == 404


def test_invalid_requests_return_400(client):
    assert client.post("/api/servers/1/scenario", json={}).status_code == 400
    assert client.post("/api/servers/1/scenario", json={"scenario": "Unknown"}).status_code == 400
    assert client.get("/api/servers/1/history?range=7d").status_code == 400


def test_restart_resets_uptime_and_next_tick_increments(client, db_path):
    restart_res = client.post("/api/servers/1/restart")
    assert restart_res.status_code == 200
    assert restart_res.get_json()["reading"]["uptime_seconds"] == 0

    record_simulation_tick(db_path)
    metrics_res = client.get("/api/servers/1/metrics")
    assert metrics_res.status_code == 200
    assert metrics_res.get_json()["reading"]["uptime_seconds"] == 5


def test_history_ordering_and_windows(client, db_path):
    sample = {
        "cpu_percent": 22.0,
        "ram_percent": 41.0,
        "storage_percent": 50.0,
        "response_time_ms": 65.0,
        "uptime_seconds": 120,
    }
    insert_reading(1, sample, timestamp=utc_ago_iso(30), db_path=db_path)
    insert_reading(1, sample, timestamp=utc_ago_iso(120), db_path=db_path)

    res_15m = client.get("/api/servers/1/history?range=15m").get_json()["readings"]
    res_1h = client.get("/api/servers/1/history?range=1h").get_json()["readings"]
    res_24h = client.get("/api/servers/1/history?range=24h").get_json()["readings"]

    assert len(res_15m) < len(res_1h) < len(res_24h)
    timestamps = [r["timestamp"] for r in res_24h]
    assert timestamps == sorted(timestamps)


def test_database_persistence_across_app_restarts(db_path):
    app1 = create_app({"DATABASE": db_path, "ENABLE_SIMULATOR_THREAD": False})
    c1 = app1.test_client()
    assert c1.post("/api/servers/1/scenario", json={"scenario": "Memory pressure"}).status_code == 200
    record_simulation_tick(db_path)

    # Create a fresh app instance pointing at the same SQLite file.
    app2 = create_app({"DATABASE": db_path, "ENABLE_SIMULATOR_THREAD": False})
    c2 = app2.test_client()
    data = c2.get("/api/servers/1/metrics").get_json()
    assert data["server"]["scenario"] == "Memory pressure"
    assert len(c2.get("/api/servers/1/history?range=15m").get_json()["readings"]) >= 2


def test_create_and_delete_host(client):
    # Create a new host
    create_res = client.post("/api/servers", json={"name": "cache-redis-01"})
    assert create_res.status_code == 201
    new_id = create_res.get_json()["server"]["id"]

    # New host immediately has metrics
    assert client.get(f"/api/servers/{new_id}/metrics").status_code == 200

    # Duplicate and invalid names are rejected
    assert client.post("/api/servers", json={"name": "cache-redis-01"}).status_code == 409
    assert client.post("/api/servers", json={"name": "bad name!"}).status_code == 400

    # Delete the created host
    assert client.delete(f"/api/servers/{new_id}").status_code == 200
    assert client.delete(f"/api/servers/{new_id}").status_code == 404

    # Cannot delete the last remaining host
    servers = client.get("/api/servers").get_json()["servers"]
    for srv in servers[:-1]:
        assert client.delete(f"/api/servers/{srv['id']}").status_code == 200
    last_id = servers[-1]["id"]
    assert client.delete(f"/api/servers/{last_id}").status_code == 400


def test_export_history_csv(client):
    res = client.get("/api/servers/1/export?range=15m")
    assert res.status_code == 200
    assert res.mimetype == "text/csv"
    assert "attachment;" in res.headers.get("Content-Disposition", "")
    lines = res.get_data(as_text=True).strip().splitlines()
    assert lines[0] == "timestamp,cpu_percent,ram_percent,storage_percent,response_time_ms,uptime_seconds"
    assert len(lines) >= 2
