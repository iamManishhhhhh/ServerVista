"""
Unit tests for ServerVista's real system metrics collector (collector.py).
"""

import time
import psutil

from collector import MetricsCollector, collect_system_metrics, get_system_info


def test_get_system_info_fields():
    info = get_system_info()
    assert info["hostname"]
    assert info["os"] in {"Darwin", "Linux", "Windows"} or len(info["os"]) > 0
    assert info["disk_mount"]


def test_collect_system_metrics_valid_ranges():
    reading = collect_system_metrics(measure_response_fn=lambda: 1.25)

    assert reading["hostname"]
    assert 0.0 <= reading["cpu_percent"] <= 100.0
    assert 0.0 <= reading["ram_percent"] <= 100.0
    assert 0 <= reading["ram_used_bytes"] <= reading["ram_total_bytes"]
    assert 0.0 <= reading["disk_percent"] <= 100.0
    assert 0 <= reading["disk_used_bytes"] <= reading["disk_total_bytes"]
    assert reading["uptime_seconds"] >= 0
    assert reading["response_time_ms"] == 1.25


def test_unavailable_measurements_return_none(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("Sensor unavailable")

    monkeypatch.setattr(psutil, "cpu_percent", fail)
    monkeypatch.setattr(psutil, "virtual_memory", fail)

    reading = collect_system_metrics(measure_response_fn=fail)
    assert reading["cpu_percent"] is None
    assert reading["ram_percent"] is None
    assert reading["ram_used_bytes"] is None
    assert reading["ram_total_bytes"] is None
    assert reading["response_time_ms"] is None
    # Disk and uptime should still be collected normally.
    assert reading["disk_percent"] is not None
    assert reading["uptime_seconds"] is not None


def test_collector_lifecycle_start_and_stop():
    calls = []
    collector = MetricsCollector(collect_once_fn=lambda: calls.append(1), interval_seconds=0.05)

    assert not collector.is_running()
    collector.start()
    assert collector.is_running()

    # Calling start() again should not spawn a second thread.
    thread_before = collector._thread
    collector.start()
    assert collector._thread is thread_before

    time.sleep(0.15)
    collector.stop()
    assert not collector.is_running()
    assert len(calls) >= 1
