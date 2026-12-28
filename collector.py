"""
Real system metrics collector for ServerVista.

Uses `psutil` to read actual CPU, RAM, disk, and OS boot uptime from the
local computer, and measures local Flask application response time.
If any measurement fails or is unavailable, it returns None rather than
inventing a replacement value.
"""

import logging
import os
import platform
import socket
import threading
import time
from typing import Callable

import psutil

logger = logging.getLogger(__name__)

COLLECTION_INTERVAL_SECONDS = 5


def get_disk_mount() -> str:
    """Return the root filesystem path for the current OS ('/' or 'C:\\')."""
    return os.path.abspath(os.sep)


def get_system_info() -> dict:
    """Collect static hardware and OS details for the local machine."""
    try:
        logical_cores = psutil.cpu_count(logical=True)
    except Exception:
        logical_cores = None

    try:
        physical_cores = psutil.cpu_count(logical=False)
    except Exception:
        physical_cores = None

    return {
        "hostname": socket.gethostname(),
        "os": platform.system(),
        "os_release": platform.release(),
        "architecture": platform.machine(),
        "cpu_cores_logical": logical_cores,
        "cpu_cores_physical": physical_cores,
        "disk_mount": get_disk_mount(),
    }


def collect_system_metrics(
    measure_response_fn: Callable[[], float | None] | None = None,
) -> dict:
    """
    Collect one snapshot of real system metrics from the local machine.

    Any metric that cannot be read is returned as None (displayed as N/A in the UI).
    """
    reading: dict = {
        "hostname": socket.gethostname(),
        "cpu_percent": None,
        "ram_percent": None,
        "ram_used_bytes": None,
        "ram_available_bytes": None,
        "ram_total_bytes": None,
        "disk_percent": None,
        "disk_used_bytes": None,
        "disk_total_bytes": None,
        "uptime_seconds": None,
        "response_time_ms": None,
    }

    try:
        reading["cpu_percent"] = round(float(psutil.cpu_percent(interval=0.1)), 1)
    except Exception as exc:
        logger.warning("CPU measurement unavailable: %s", exc)

    try:
        mem = psutil.virtual_memory()
        reading["ram_percent"] = round(float(mem.percent), 1)
        reading["ram_used_bytes"] = int(mem.used)
        reading["ram_available_bytes"] = int(mem.available)
        reading["ram_total_bytes"] = int(mem.total)
    except Exception as exc:
        logger.warning("RAM measurement unavailable: %s", exc)

    try:
        disk = psutil.disk_usage(get_disk_mount())
        reading["disk_percent"] = round(float(disk.percent), 1)
        reading["disk_used_bytes"] = int(disk.used)
        reading["disk_total_bytes"] = int(disk.total)
    except Exception as exc:
        logger.warning("Disk measurement unavailable: %s", exc)

    try:
        reading["uptime_seconds"] = max(0, int(time.time() - psutil.boot_time()))
    except Exception as exc:
        logger.warning("Uptime measurement unavailable: %s", exc)

    if measure_response_fn is not None:
        try:
            measured = measure_response_fn()
            if measured is not None:
                reading["response_time_ms"] = round(float(measured), 2)
        except Exception as exc:
            logger.warning("Application response time measurement unavailable: %s", exc)

    return reading


class MetricsCollector:
    """Manages a single background thread that collects metrics on a fixed interval."""

    def __init__(
        self,
        collect_once_fn: Callable[[], None],
        interval_seconds: float = COLLECTION_INTERVAL_SECONDS,
    ) -> None:
        self._collect_once_fn = collect_once_fn
        self.interval_seconds = interval_seconds
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def is_running(self) -> bool:
        """Return True if the background collector thread is currently alive."""
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """Start the collector thread if it is not already running."""
        with self._lock:
            if self.is_running():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run_loop,
                daemon=True,
                name="servervista-collector",
            )
            self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        """Signal the collector thread to stop and wait up to `timeout` seconds."""
        with self._lock:
            if self._thread is None:
                return
            self._stop_event.set()
            thread = self._thread
        thread.join(timeout=timeout)
        with self._lock:
            if not thread.is_alive():
                self._thread = None

    def _run_loop(self) -> None:
        """Collect metrics repeatedly until stop() is called."""
        while not self._stop_event.wait(self.interval_seconds):
            try:
                self._collect_once_fn()
            except Exception as exc:
                logger.warning("Collector tick failed: %s", exc)
