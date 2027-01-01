"""Collect opted-in host metrics and send them to the ServerVista account API."""
import json
import argparse
import getpass
import logging
import math
import os
import platform
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

import psutil

LOG = logging.getLogger("servervista_agent")
DEFAULT_INTERVAL = 15
_last_network_sample = None


def endpoint_url(base_url: str) -> str:
    parsed = urlparse(base_url)
    if parsed.scheme not in {"https", "http"} or not parsed.netloc:
        raise ValueError("SERVERVISTA_URL must be a complete http(s) URL.")
    if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("ServerVista agent requires HTTPS outside localhost.")
    return base_url.rstrip("/") + "/api/agent/snapshot"


def collect_reading() -> dict:
    """Return only the documented aggregate system metrics."""
    global _last_network_sample
    cpu = float(psutil.cpu_percent(interval=0.1))
    memory = psutil.virtual_memory()
    disk = psutil.disk_usage(os.path.abspath(os.sep))
    network = psutil.net_io_counters()
    sampled_at = time.monotonic()
    download_mbps = upload_mbps = None
    if _last_network_sample is not None:
        previous_at, previous_recv, previous_sent = _last_network_sample
        elapsed = sampled_at - previous_at
        if elapsed > 0:
            download_mbps = round(max(0, network.bytes_recv - previous_recv) * 8 / elapsed / 1_000_000, 3)
            upload_mbps = round(max(0, network.bytes_sent - previous_sent) * 8 / elapsed / 1_000_000, 3)
    _last_network_sample = (sampled_at, network.bytes_recv, network.bytes_sent)
    return {
        "hostname": socket.gethostname(),
        "os": platform.system(),
        "cpu_percent": round(cpu, 1) if math.isfinite(cpu) and 0 <= cpu <= 100 else None,
        "ram_percent": round(float(memory.percent), 1),
        "ram_used_bytes": int(memory.used),
        "ram_available_bytes": int(memory.available),
        "ram_total_bytes": int(memory.total),
        "disk_percent": round(float(disk.percent), 1),
        "disk_used_bytes": int(disk.used),
        "disk_total_bytes": int(disk.total),
        "network_download_mbps": download_mbps,
        "network_upload_mbps": upload_mbps,
        "network_bytes_received": int(network.bytes_recv),
        "network_bytes_sent": int(network.bytes_sent),
        "uptime_seconds": max(0, int(time.time() - psutil.boot_time())),
        "response_time_ms": None,
    }


def send_reading(url: str, token: str, reading: dict) -> tuple[int, str]:
    payload = json.dumps(reading, separators=(",", ":")).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    context = ssl.create_default_context()
    try:
        with urllib.request.urlopen(request, timeout=12, context=context) as response:
            body = response.read(2048).decode("utf-8", "replace")
            return response.status, body
    except urllib.error.HTTPError as exc:
        body = exc.read(2048).decode("utf-8", "replace")
        return exc.code, body


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    parser = argparse.ArgumentParser(description="Send opted-in device metrics to ServerVista.")
    parser.add_argument("--server-url", default=os.environ.get("SERVERVISTA_URL", ""))
    args = parser.parse_args()
    base_url = args.server_url.strip()
    token = os.environ.get("SERVERVISTA_DEVICE_TOKEN", "").strip()
    if not base_url:
        print("Provide --server-url or set SERVERVISTA_URL first.", file=sys.stderr)
        return 2
    if not token:
        token = getpass.getpass("Paste the one-time device token (input hidden): ").strip()
    if not token:
        print("A device token is required.", file=sys.stderr)
        return 2
    try:
        url = endpoint_url(base_url)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    print("ServerVista will send CPU, memory, disk, uptime, OS name, and hostname.")
    print("It does not send files, process names, browser data, or passwords.")
    print("Readings are private to your account and kept for 24 hours.")
    if input("Type YES to allow this computer to send readings: ").strip() != "YES":
        print("No readings sent.")
        return 0

    interval = DEFAULT_INTERVAL
    try:
        interval = max(5, int(os.environ.get("SERVERVISTA_INTERVAL_SECONDS", DEFAULT_INTERVAL)))
    except ValueError:
        print("SERVERVISTA_INTERVAL_SECONDS must be a number of seconds.", file=sys.stderr)
        return 2

    retry_delay = interval
    last_response_ms = None
    print(f"Monitoring this computer every {interval} seconds. Press Ctrl+C to stop.")
    while True:
        try:
            reading = collect_reading()
            reading["response_time_ms"] = last_response_ms
            request_started = time.perf_counter()
            status, body = send_reading(url, token, reading)
            round_trip_ms = round((time.perf_counter() - request_started) * 1000, 2)
            if status in {401, 403}:
                LOG.error("Device token is invalid or revoked; stop and enroll the device again.")
                return 1
            if status == 409 and "Monitoring is paused" in body:
                LOG.info("Monitoring is paused in the account dashboard; checking again after the normal interval.")
                retry_delay = interval
            elif status == 429:
                LOG.warning("Server rate limit reached; retrying after the normal interval.")
                retry_delay = interval
            elif status >= 400:
                LOG.warning("Server returned HTTP %s: %s", status, body)
                retry_delay = min(max(interval, retry_delay * 2), 300)
            else:
                last_response_ms = round_trip_ms
                LOG.info("Reading sent successfully.")
                retry_delay = interval
        except (OSError, psutil.Error, ValueError) as exc:
            LOG.warning("Could not send a reading: %s", exc)
            retry_delay = min(max(interval, retry_delay * 2), 300)
        time.sleep(retry_delay)


if __name__ == "__main__":
    raise SystemExit(main())
