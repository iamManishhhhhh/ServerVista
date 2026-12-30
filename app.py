"""
Main Flask application for ServerVista (Real System Telemetry).

Uses the Flask application factory pattern (`create_app`) and a single
MetricsCollector background thread so all connected browser tabs share the
same persisted SQLite readings without duplicate collection.

Note on multi-worker deployments:
Because the collector runs in-process, ServerVista is designed for a single
process (such as `python app.py` or `gunicorn -w 1`). Running multiple worker
processes would start one collector per worker.
"""

import atexit
import csv
from datetime import datetime, timezone
import hmac
import io
import math
import os
import sqlite3
from pathlib import Path
import threading
import time
from flask import Flask, Response, jsonify, render_template, request

from collector import (
    COLLECTION_INTERVAL_SECONDS,
    MetricsCollector,
    collect_system_metrics,
    get_system_info,
)
from database import (
    DEFAULT_DB_PATH,
    delete_all_readings,
    get_history_readings,
    get_latest_reading,
    get_privacy_settings,
    init_db,
    iter_history_readings,
    insert_reading,
    parse_utc_iso,
    prune_old_readings,
    update_privacy_settings,
    utc_ago_iso,
)

# Supported history windows mapped to minutes.
HISTORY_WINDOWS = {
    "15m": 15,
    "1h": 60,
    "24h": 24 * 60,
}

RETENTION_HOURS = 24
MAX_CHART_POINTS = 180
PRUNE_EVERY_N_TICKS = 60

# Process-level guard so repeated create_app() calls never leave duplicate collectors.
_collector_lock = threading.Lock()
_collection_lock = threading.Lock()
_active_collector: MetricsCollector | None = None


def _validate_positive_number(value, name: str) -> float:
    """Validate that a config setting is a positive int/float (and not a bool)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a positive number, got {value!r}.")
    return float(value)


def _validate_positive_int(value, name: str) -> int:
    """Validate that a config setting is a positive integer (and not a bool)."""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer, got {value!r}.")
    return value


def measure_app_response_ms(app: Flask) -> float:
    """
    Measure the elapsed time (in milliseconds) of an in-process Flask request
    to `/api/health` using `app.test_client()`.

    This measures Flask routing and JSON serialization overhead and excludes
    network/TCP transit time.
    """
    client = app.test_client()
    start = time.perf_counter()
    client.get("/api/health")
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    return round(elapsed_ms, 2)


def collect_and_store_reading(app: Flask) -> dict | None:
    """Collect one real system snapshot if consent is allowed and not paused."""
    db_path = app.config["DATABASE"]
    privacy = get_privacy_settings(db_path=db_path)
    if privacy["consent_status"] != "allowed" or privacy["monitoring_paused"]:
        return None

    reading = collect_system_metrics(
        measure_response_fn=lambda: measure_app_response_ms(app)
    )

    with _collection_lock:
        # Re-check after measurement in case the user paused or declined mid-flight.
        latest_privacy = get_privacy_settings(db_path=db_path)
        if latest_privacy["consent_status"] != "allowed" or latest_privacy["monitoring_paused"]:
            return None
        saved = insert_reading(reading, db_path=db_path)

        tick_state = app.extensions.setdefault("tick_state", {"count": 0})
        tick_state["count"] += 1
        if tick_state["count"] % app.config["PRUNE_EVERY_N_TICKS"] == 0:
            prune_old_readings(retention_hours=app.config["RETENTION_HOURS"], db_path=db_path)

    return saved


def create_app(test_config: dict | None = None) -> Flask:
    """Create and configure the Flask application."""
    global _active_collector

    default_interval = float(os.environ.get("SERVERVISTA_COLLECTION_INTERVAL", COLLECTION_INTERVAL_SECONDS))
    default_retention = int(os.environ.get("SERVERVISTA_RETENTION_HOURS", RETENTION_HOURS))

    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        DATABASE=Path(DEFAULT_DB_PATH),
        ENABLE_COLLECTOR_THREAD=True,
        COLLECTION_INTERVAL=default_interval,
        RETENTION_HOURS=default_retention,
        PRUNE_EVERY_N_TICKS=PRUNE_EVERY_N_TICKS,
        STALE_AFTER_SECONDS=None,
        ACCESS_USERNAME=os.environ.get("SERVERVISTA_ACCESS_USERNAME", "servervista"),
        ACCESS_PASSWORD=os.environ.get("SERVERVISTA_ACCESS_PASSWORD", ""),
        REQUIRE_ACCESS_AUTH=(
            os.environ.get("SERVERVISTA_REQUIRE_AUTH", "").lower()
            in {"1", "true", "yes", "on"}
            or os.environ.get("HOST", "127.0.0.1")
            not in {"127.0.0.1", "localhost", "::1"}
        ),
    )

    if test_config:
        app.config.update(test_config)

    if app.config["REQUIRE_ACCESS_AUTH"] and not app.config["ACCESS_PASSWORD"]:
        raise RuntimeError(
            "SERVERVISTA_ACCESS_PASSWORD is required when SERVERVISTA_REQUIRE_AUTH is enabled."
        )
    if app.config["REQUIRE_ACCESS_AUTH"] and len(app.config["ACCESS_PASSWORD"]) < 16:
        raise RuntimeError(
            "SERVERVISTA_ACCESS_PASSWORD must be at least 16 characters when auth is required."
        )

    interval = _validate_positive_number(app.config["COLLECTION_INTERVAL"], "COLLECTION_INTERVAL")
    retention = _validate_positive_number(app.config["RETENTION_HOURS"], "RETENTION_HOURS")
    prune_every = _validate_positive_int(app.config["PRUNE_EVERY_N_TICKS"], "PRUNE_EVERY_N_TICKS")

    if app.config["STALE_AFTER_SECONDS"] is None:
        app.config["STALE_AFTER_SECONDS"] = max(interval * 3.0, 15.0)
    else:
        _validate_positive_number(app.config["STALE_AFTER_SECONDS"], "STALE_AFTER_SECONDS")

    app.config["COLLECTION_INTERVAL"] = interval
    app.config["RETENTION_HOURS"] = retention
    app.config["PRUNE_EVERY_N_TICKS"] = prune_every

    @app.before_request
    def require_access_auth():
        """Protect the dashboard and its telemetry/control APIs when configured."""
        if request.endpoint == "api_health":
            return None
        password = app.config["ACCESS_PASSWORD"]
        if not password:
            return None
        credentials = request.authorization
        username_ok = bool(credentials) and hmac.compare_digest(
            (credentials.username or "").encode("utf-8"),
            app.config["ACCESS_USERNAME"].encode("utf-8"),
        )
        password_ok = bool(credentials) and hmac.compare_digest(
            (credentials.password or "").encode("utf-8"), password.encode("utf-8")
        )
        if username_ok and password_ok:
            return None
        response = jsonify({"error": "Authentication required."})
        response.status_code = 401
        response.headers["WWW-Authenticate"] = 'Basic realm="ServerVista", charset="UTF-8"'
        response.headers["Cache-Control"] = "no-store"
        return response

    db_path = app.config["DATABASE"]
    init_db(db_path)

    @app.route("/")
    def index():
        """Render the ServerVista dashboard page without exposing host info before consent."""
        privacy = get_privacy_settings(db_path=db_path)
        if privacy["consent_status"] == "allowed":
            system = get_system_info()
        else:
            system = {
                "hostname": "Consent required",
                "os": "Local host",
                "os_release": "",
                "architecture": "—",
                "cpu_cores_logical": None,
                "cpu_cores_physical": None,
                "disk_mount": "—",
            }
        return render_template("index.html", system=system)

    @app.route("/api/health", methods=["GET"])
    def api_health():
        """Lightweight health endpoint used to measure Flask app response time."""
        return jsonify({"status": "ok"})

    @app.route("/api/ready", methods=["GET"])
    def api_ready():
        """Report whether consent is granted and stored telemetry is recent and valid."""
        try:
            privacy = get_privacy_settings(db_path=db_path)
            if privacy["consent_status"] != "allowed" or privacy["monitoring_paused"]:
                return jsonify({"status": "not_ready", "reason": "consent_required_or_paused"}), 503

            reading = get_latest_reading(db_path=db_path)
            if reading is None:
                return jsonify({"status": "not_ready", "reason": "no_readings"}), 503

            core_metrics = (
                reading.get("cpu_percent"),
                reading.get("ram_percent"),
                reading.get("disk_percent"),
                reading.get("uptime_seconds"),
            )
            if all(m is None for m in core_metrics):
                return jsonify({"status": "not_ready", "reason": "all_metrics_unavailable"}), 503

            age = (datetime.now(timezone.utc) - parse_utc_iso(reading["timestamp"])).total_seconds()
            if age < -app.config["STALE_AFTER_SECONDS"] or age > app.config["STALE_AFTER_SECONDS"]:
                return jsonify({"status": "not_ready", "reason": "stale_or_future_reading"}), 503
        except (sqlite3.Error, ValueError):
            return jsonify({"status": "not_ready", "reason": "reading_unavailable"}), 503
        return jsonify({"status": "ready"})

    @app.route("/api/system", methods=["GET"])
    def api_system():
        """Return static hardware and OS metadata if consent is granted."""
        privacy = get_privacy_settings(db_path=db_path)
        if privacy["consent_status"] != "allowed":
            return jsonify({"error": "User consent required."}), 403
        return jsonify(get_system_info())

    @app.route("/api/metrics", methods=["GET"])
    def api_metrics():
        """Return the latest real system reading without collecting if consent is not allowed."""
        privacy = get_privacy_settings(db_path=db_path)
        if privacy["consent_status"] != "allowed":
            return jsonify({
                "system": None,
                "reading": None,
                "consent_status": privacy["consent_status"],
                "monitoring_paused": privacy["monitoring_paused"],
                "is_stale": False,
                "status": "consent_required",
            })

        reading = get_latest_reading(db_path=db_path)
        if reading is None and not privacy["monitoring_paused"]:
            reading = collect_and_store_reading(app)

        if reading is None:
            return jsonify({
                "system": get_system_info(),
                "reading": None,
                "consent_status": privacy["consent_status"],
                "monitoring_paused": privacy["monitoring_paused"],
                "is_stale": False,
                "status": "paused" if privacy["monitoring_paused"] else "no_data",
            })

        reading_dt = parse_utc_iso(reading["timestamp"])
        raw_age = (datetime.now(timezone.utc) - reading_dt).total_seconds()
        age_seconds = max(0.0, raw_age)
        is_stale = abs(raw_age) > app.config["STALE_AFTER_SECONDS"]

        status = "paused" if privacy["monitoring_paused"] else ("stale" if is_stale else "live")
        return jsonify({
            "system": get_system_info(),
            "reading": reading,
            "age_seconds": round(age_seconds, 1),
            "is_stale": is_stale,
            "consent_status": privacy["consent_status"],
            "monitoring_paused": privacy["monitoring_paused"],
            "status": status,
        })

    @app.route("/api/history", methods=["GET"])
    def api_history():
        """Return ordered historical readings for the requested time window."""
        window = request.args.get("range", "15m")
        if window not in HISTORY_WINDOWS:
            return jsonify({
                "error": "Invalid range. Choose one of: 15m, 1h, 24h."
            }), 400

        since_iso = utc_ago_iso(HISTORY_WINDOWS[window])
        readings = get_history_readings(
            since_iso=since_iso,
            max_points=MAX_CHART_POINTS,
            db_path=db_path,
        )
        return jsonify({
            "range": window,
            "count": len(readings),
            "readings": readings,
        })

    @app.route("/api/history/export", methods=["GET"])
    def api_history_export():
        """Export historical readings for the requested window as CSV."""
        window = request.args.get("range", "15m")
        if window not in HISTORY_WINDOWS:
            return jsonify({
                "error": "Invalid range. Choose one of: 15m, 1h, 24h."
            }), 400

        since_iso = utc_ago_iso(HISTORY_WINDOWS[window])
        columns = [
            "timestamp", "hostname", "cpu_percent",
            "ram_percent", "ram_used_bytes", "ram_available_bytes", "ram_total_bytes",
            "disk_percent", "disk_used_bytes", "disk_total_bytes",
            "uptime_seconds", "response_time_ms",
        ]

        def csv_rows():
            buffer = io.StringIO()
            writer = csv.writer(buffer)
            writer.writerow(columns)
            yield buffer.getvalue()
            for row in iter_history_readings(since_iso, db_path=db_path):
                buffer.seek(0)
                buffer.truncate(0)
                writer.writerow([row[column] for column in columns])
                yield buffer.getvalue()

        return Response(
            csv_rows(),
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename=servervista-{window}.csv"},
        )

    @app.route("/api/history", methods=["DELETE"])
    def api_history_delete():
        """Delete all stored telemetry history."""
        deleted = delete_all_readings(db_path=db_path)
        return jsonify({
            "deleted_count": deleted,
            "message": "All telemetry history deleted.",
        })

    def _sync_collector() -> None:
        """Start or stop the background collector based on consent and pause state."""
        global _active_collector
        privacy = get_privacy_settings(db_path=db_path)
        should_run = (
            app.config["ENABLE_COLLECTOR_THREAD"]
            and (not app.debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true")
            and privacy["consent_status"] == "allowed"
            and not privacy["monitoring_paused"]
        )
        with _collector_lock:
            if should_run:
                if _active_collector is not None and _active_collector is not collector and _active_collector.is_running():
                    _active_collector.stop()
                collector.start()
                _active_collector = collector
            else:
                if collector.is_running():
                    collector.stop()

    @app.route("/api/privacy", methods=["GET"])
    def api_privacy_get():
        """Return current consent, pause, retention, and collected data categories."""
        privacy = get_privacy_settings(db_path=db_path)
        return jsonify({
            **privacy,
            "retention_hours": app.config["RETENTION_HOURS"],
            "collection_interval_seconds": app.config["COLLECTION_INTERVAL"],
            "storage_location": "instance/servervista.db (SQLite)",
            "collected_categories": [
                "CPU utilization (%)",
                "RAM usage & capacity (bytes / %)",
                "Disk usage & capacity (bytes / %)",
                "Operating system uptime (seconds since boot)",
                "Machine hostname & OS metadata",
                "Local Flask application response time (ms)",
            ],
        })

    @app.route("/api/privacy/consent", methods=["POST"])
    def api_privacy_consent():
        """Allow or decline local system monitoring."""
        payload = request.get_json(silent=True) or {}
        choice = payload.get("consent")
        if choice not in {"allowed", "declined"}:
            return jsonify({"error": "Consent must be 'allowed' or 'declined'."}), 400

        paused = False if choice == "allowed" else True
        updated = update_privacy_settings(
            consent_status=choice,
            monitoring_paused=paused,
            db_path=db_path,
        )
        _sync_collector()
        if choice == "allowed" and get_latest_reading(db_path=db_path) is None:
            collect_and_store_reading(app)
        return jsonify(updated)

    @app.route("/api/privacy/pause", methods=["POST"])
    def api_privacy_pause():
        """Pause background metric collection."""
        updated = update_privacy_settings(monitoring_paused=True, db_path=db_path)
        _sync_collector()
        return jsonify(updated)

    @app.route("/api/privacy/resume", methods=["POST"])
    def api_privacy_resume():
        """Resume background metric collection if consent is allowed."""
        privacy = get_privacy_settings(db_path=db_path)
        if privacy["consent_status"] != "allowed":
            return jsonify({"error": "Cannot resume monitoring without user consent."}), 403
        updated = update_privacy_settings(monitoring_paused=False, db_path=db_path)
        _sync_collector()
        return jsonify(updated)

    collector = MetricsCollector(
        collect_once_fn=lambda: collect_and_store_reading(app),
        interval_seconds=app.config["COLLECTION_INTERVAL"],
    )
    app.extensions["collector"] = collector

    initial_privacy = get_privacy_settings(db_path=db_path)
    if (
        initial_privacy["consent_status"] == "allowed"
        and not initial_privacy["monitoring_paused"]
        and get_latest_reading(db_path=db_path) is None
    ):
        collect_and_store_reading(app)

    _sync_collector()
    atexit.register(collector.stop)

    return app


if __name__ == "__main__":
    debug_mode = os.environ.get("FLASK_DEBUG", "0") == "1"
    app = create_app({"DEBUG": debug_mode})
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", 5001))
    app.run(debug=debug_mode, host=host, port=port)
