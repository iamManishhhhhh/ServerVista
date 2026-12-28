"""
Unit tests for ServerVista's real system metrics collector (collector.py).
"""

from types import SimpleNamespace
import time
import psutil

from collector import MetricsCollector, collect_system_metrics, get_system_info


def test_get_system_info_fields():
    info = get_system_info()
    assert info["hostname"]
    assert len(info["os"]) > 0
    assert info["disk_mount"]


def test_collect_system_metrics_controlled_fixture(monkeypatch):
    monkeypatch.setattr(psutil, "cpu_percent", lambda interval=0.1: 37.4)
    monkeypatch.setattr(
        psutil,
        "virtual_memory",
        lambda: SimpleNamespace(percent=61.2, used=8_000_000_000, available=6_208_000_000, total=16_000_000_000),
    )
    monkeypatch.setattr(
        psutil,
        "disk_usage",
        lambda path: SimpleNamespace(percent=45.0, used=90_000_000_000, total=200_000_000_000),
    )
    monkeypatch.setattr(psutil, "boot_time", lambda: time.time() - 500)

    reading = collect_system_metrics(measure_response_fn=lambda: 1.25)

    assert reading["cpu_percent"] == 37.4
    assert reading["ram_percent"] == 61.2
    assert reading["ram_available_bytes"] == 6_208_000_000
    assert reading["ram_used_bytes"] == 8_000_000_000
    assert reading["ram_total_bytes"] == 16_000_000_000
    assert reading["disk_percent"] == 45.0
    assert reading["disk_used_bytes"] == 90_000_000_000
    assert reading["disk_total_bytes"] == 200_000_000_000
    assert 495 <= reading["uptime_seconds"] <= 505
    assert reading["response_time_ms"] == 1.25


def test_unavailable_os_metrics_return_none(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("Sensor unavailable")

    monkeypatch.setattr(psutil, "cpu_percent", fail)
    monkeypatch.setattr(psutil, "virtual_memory", fail)
    monkeypatch.setattr(psutil, "disk_usage", fail)
    monkeypatch.setattr(psutil, "boot_time", fail)

    reading = collect_system_metrics(measure_response_fn=fail)
    assert reading["cpu_percent"] is None
    assert reading["ram_percent"] is None
    assert reading["ram_used_bytes"] is None
    assert reading["ram_total_bytes"] is None
    assert reading["disk_percent"] is None
    assert reading["disk_used_bytes"] is None
    assert reading["disk_total_bytes"] is None
    assert reading["uptime_seconds"] is None
    assert reading["response_time_ms"] is None


def test_collector_lifecycle_and_duplicate_start_prevention():
    calls = []
    collector = MetricsCollector(collect_once_fn=lambda: calls.append(1), interval_seconds=0.05)

    assert not collector.is_running()
    collector.start()
    assert collector.is_running()

    # Calling start() again must not spawn a second thread.
    thread_before = collector._thread
    collector.start()
    assert collector._thread is thread_before

    time.sleep(0.15)
    collector.stop()
    assert not collector.is_running()
    assert len(calls) >= 1
