"""
Main Flask application for ServerVista (Real System Telemetry).

Uses the Flask application factory pattern (`create_app`) and a single
MetricsCollector background thread so all connected browser tabs share the
same persisted SQLite readings without duplicate collection.
"""

import atexit
import os
from pathlib import Path
import time
from flask import Flask, jsonify, render_template, request

from collector import (
    COLLECTION_INTERVAL_SECONDS,
    MetricsCollector,
    collect_system_metrics,
    get_system_info,
)
from database import (
    DEFAULT_DB_PATH,
    get_history_readings,
    get_latest_reading,
    init_db,
    insert_reading,
    prune_old_readings,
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


def measure_app_response_ms(app: Flask) -> float:
    """
    Measure the elapsed time (in milliseconds) of a real local request
    through the Flask application to `/api/health`.
    """
    client = app.test_client()
    start = time.perf_counter()
    client.get("/api/health")
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    return round(elapsed_ms, 2)


def collect_and_store_reading(app: Flask) -> dict:
    """Collect one real system snapshot, store it in SQLite, and prune old rows."""
    db_path = app.config["DATABASE"]
    reading = collect_system_metrics(
        measure_response_fn=lambda: measure_app_response_ms(app)
    )
    saved = insert_reading(reading, db_path=db_path)
    prune_old_readings(retention_hours=app.config["RETENTION_HOURS"], db_path=db_path)
    return saved


def create_app(test_config: dict | None = None) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        DATABASE=Path(DEFAULT_DB_PATH),
        ENABLE_COLLECTOR_THREAD=True,
        COLLECTION_INTERVAL=COLLECTION_INTERVAL_SECONDS,
        RETENTION_HOURS=RETENTION_HOURS,
    )

    if test_config:
        app.config.update(test_config)

    db_path = app.config["DATABASE"]
    init_db(db_path)

    @app.route("/")
    def index():
        """Render the ServerVista dashboard page."""
        return render_template("index.html", system=get_system_info())

    @app.route("/api/health", methods=["GET"])
    def api_health():
        """Lightweight health endpoint used to measure Flask app response time."""
        return jsonify({"status": "ok"})

    @app.route("/api/system", methods=["GET"])
    def api_system():
        """Return static hardware and OS metadata for this machine."""
        return jsonify(get_system_info())

    @app.route("/api/metrics", methods=["GET"])
    def api_metrics():
        """Return the latest real system reading from SQLite."""
        reading = get_latest_reading(db_path=db_path)
        if reading is None:
            reading = collect_and_store_reading(app)
        return jsonify({
            "system": get_system_info(),
            "reading": reading,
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

    # Seed one real reading on startup if the table is empty.
    if get_latest_reading(db_path=db_path) is None:
        collect_and_store_reading(app)

    collector = MetricsCollector(
        collect_once_fn=lambda: collect_and_store_reading(app),
        interval_seconds=app.config["COLLECTION_INTERVAL"],
    )
    app.extensions["collector"] = collector

    # Avoid starting duplicate collectors when Flask's debug reloader spawns a parent process.
    is_reloader_child = os.environ.get("WERKZEUG_RUN_MAIN") == "true"
    if app.config["ENABLE_COLLECTOR_THREAD"] and (not app.debug or is_reloader_child):
        collector.start()
        atexit.register(collector.stop)

    return app


if __name__ == "__main__":
    app = create_app()
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", 5001))
    app.run(debug=True, host=host, port=port)
