"""
Main Flask application for ServerVista.

Uses the Flask application factory pattern (`create_app`) and a single
background simulation thread so all connected browser tabs share the same
consistent server readings without generating duplicates.
"""

import csv
import io
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from flask import Flask, Response, jsonify, render_template, request

from database import (
    DEFAULT_DB_PATH,
    create_server,
    delete_server,
    get_history_readings,
    get_latest_reading,
    get_server,
    init_db,
    insert_reading,
    list_scenarios,
    list_servers,
    prune_old_readings,
    scenario_exists,
    update_server_scenario,
    utc_ago_iso,
)
from simulator import (
    TICK_INTERVAL_SECONDS,
    generate_initial_reading,
    generate_next_reading,
    generate_restart_reading,
)

# Supported history windows mapped to minutes.
HISTORY_WINDOWS = {
    "15m": 15,
    "1h": 60,
    "24h": 24 * 60,
}

RETENTION_HOURS = 24
MAX_CHART_POINTS = 180


def record_simulation_tick(db_path: Path | str) -> None:
    """Generate and store one new reading for every server, then prune old data."""
    for server in list_servers(db_path=db_path):
        latest = get_latest_reading(server["id"], db_path=db_path)
        next_reading = generate_next_reading(latest, scenario=server["scenario"])
        insert_reading(server["id"], next_reading, db_path=db_path)
    prune_old_readings(retention_hours=RETENTION_HOURS, db_path=db_path)


def _seed_initial_readings(db_path: Path | str) -> None:
    """Ensure every server has at least one reading right after startup."""
    for server in list_servers(db_path=db_path):
        if get_latest_reading(server["id"], db_path=db_path) is None:
            initial = generate_initial_reading(server["scenario"])
            insert_reading(server["id"], initial, db_path=db_path)


def _start_background_ticker(db_path: Path | str, interval: int = TICK_INTERVAL_SECONDS) -> None:
    """Run the simulation loop in a daemon thread so it stops when Flask exits."""
    def _loop() -> None:
        while True:
            time.sleep(interval)
            try:
                record_simulation_tick(db_path)
            except Exception:
                # Keep the background thread alive even if a transient DB lock occurs.
                pass

    thread = threading.Thread(target=_loop, daemon=True, name="servervista-simulator")
    thread.start()


def create_app(test_config: dict | None = None) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        DATABASE=Path(DEFAULT_DB_PATH),
        ENABLE_SIMULATOR_THREAD=True,
    )

    if test_config:
        app.config.update(test_config)

    db_path = app.config["DATABASE"]
    init_db(db_path)
    _seed_initial_readings(db_path)

    # Avoid starting duplicate threads when Flask's debug reloader spawns a parent process.
    is_reloader_child = os.environ.get("WERKZEUG_RUN_MAIN") == "true"
    if app.config["ENABLE_SIMULATOR_THREAD"] and (not app.debug or is_reloader_child):
        _start_background_ticker(db_path)

    @app.route("/")
    def index():
        """Render the ServerVista dashboard page."""
        servers = list_servers(db_path=db_path)
        return render_template("index.html", servers=servers)

    @app.route("/api/servers", methods=["GET"])
    def api_list_servers():
        """Return all fictional servers."""
        return jsonify({"servers": list_servers(db_path=db_path)})

    @app.route("/api/servers", methods=["POST"])
    def api_create_server():
        """Create a new fictional server and seed its initial reading."""
        payload = request.get_json(silent=True) or {}
        raw_name = payload.get("name")
        if not raw_name or not isinstance(raw_name, str):
            return jsonify({"error": "Request body must include a 'name' string."}), 400

        name = raw_name.strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]{2,40}", name):
            return jsonify({
                "error": "Host name must be 2-40 characters (letters, numbers, ., _, -)."
            }), 400

        scenario_name = payload.get("scenario", "Normal")
        if not isinstance(scenario_name, str) or not scenario_exists(scenario_name, db_path=db_path):
            return jsonify({"error": f"Unknown scenario '{scenario_name}'."}), 400

        try:
            server = create_server(name=name, scenario=scenario_name, db_path=db_path)
        except sqlite3.IntegrityError:
            return jsonify({"error": f"Host '{name}' already exists."}), 409

        initial = generate_initial_reading(scenario_name)
        insert_reading(server["id"], initial, db_path=db_path)
        return jsonify({"server": server, "message": f"Host {name} created."}), 201

    @app.route("/api/servers/<int:server_id>", methods=["DELETE"])
    def api_delete_server(server_id: int):
        """Delete a fictional server unless it is the last remaining host."""
        server = get_server(server_id, db_path=db_path)
        if server is None:
            return jsonify({"error": f"Server {server_id} not found"}), 404

        if len(list_servers(db_path=db_path)) <= 1:
            return jsonify({"error": "Cannot delete the last remaining host."}), 400

        delete_server(server_id, db_path=db_path)
        return jsonify({"message": f"Host {server['name']} deleted."})

    @app.route("/api/scenarios", methods=["GET"])
    def api_list_scenarios():
        """Return all supported simulation scenarios."""
        return jsonify({"scenarios": list_scenarios(db_path=db_path)})

    @app.route("/api/servers/<int:server_id>/metrics", methods=["GET"])
    def api_server_metrics(server_id: int):
        """Return the latest reading for a given server."""
        server = get_server(server_id, db_path=db_path)
        if server is None:
            return jsonify({"error": f"Server {server_id} not found"}), 404

        reading = get_latest_reading(server_id, db_path=db_path)
        return jsonify({"server": server, "reading": reading})

    @app.route("/api/servers/<int:server_id>/history", methods=["GET"])
    def api_server_history(server_id: int):
        """Return historical readings for a server within a time window."""
        server = get_server(server_id, db_path=db_path)
        if server is None:
            return jsonify({"error": f"Server {server_id} not found"}), 404

        window = request.args.get("range", "15m")
        if window not in HISTORY_WINDOWS:
            return jsonify({
                "error": "Invalid range. Choose one of: 15m, 1h, 24h."
            }), 400

        since_iso = utc_ago_iso(HISTORY_WINDOWS[window])
        readings = get_history_readings(
            server_id=server_id,
            since_iso=since_iso,
            max_points=MAX_CHART_POINTS,
            db_path=db_path,
        )
        return jsonify({
            "server": server,
            "range": window,
            "readings": readings,
        })

    @app.route("/api/servers/<int:server_id>/export", methods=["GET"])
    def api_export_history(server_id: int):
        """Export historical readings as a downloadable CSV file."""
        server = get_server(server_id, db_path=db_path)
        if server is None:
            return jsonify({"error": f"Server {server_id} not found"}), 404

        window = request.args.get("range", "15m")
        if window not in HISTORY_WINDOWS:
            return jsonify({
                "error": "Invalid range. Choose one of: 15m, 1h, 24h."
            }), 400

        since_iso = utc_ago_iso(HISTORY_WINDOWS[window])
        readings = get_history_readings(
            server_id=server_id,
            since_iso=since_iso,
            max_points=10000,
            db_path=db_path,
        )

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "timestamp",
            "cpu_percent",
            "ram_percent",
            "storage_percent",
            "response_time_ms",
            "uptime_seconds",
        ])
        for row in readings:
            writer.writerow([
                row["timestamp"],
                row["cpu_percent"],
                row["ram_percent"],
                row["storage_percent"],
                row["response_time_ms"],
                row["uptime_seconds"],
            ])

        filename = f"{server['name']}-{window}.csv"
        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )

    @app.route("/api/servers/<int:server_id>/scenario", methods=["POST"])
    def api_change_scenario(server_id: int):
        """Change a server's active simulation scenario."""
        server = get_server(server_id, db_path=db_path)
        if server is None:
            return jsonify({"error": f"Server {server_id} not found"}), 404

        payload = request.get_json(silent=True) or {}
        scenario_name = payload.get("scenario")
        if not scenario_name or not isinstance(scenario_name, str):
            return jsonify({"error": "Request body must include a 'scenario' string."}), 400

        if not scenario_exists(scenario_name, db_path=db_path):
            return jsonify({"error": f"Unknown scenario '{scenario_name}'."}), 400

        updated = update_server_scenario(server_id, scenario_name, db_path=db_path)
        return jsonify({
            "server": updated,
            "message": f"Scenario updated to {scenario_name}.",
        })

    @app.route("/api/servers/<int:server_id>/restart", methods=["POST"])
    def api_restart_server(server_id: int):
        """Simulate a server restart, resetting uptime to 0."""
        server = get_server(server_id, db_path=db_path)
        if server is None:
            return jsonify({"error": f"Server {server_id} not found"}), 404

        latest = get_latest_reading(server_id, db_path=db_path)
        restart_reading = generate_restart_reading(latest, scenario=server["scenario"])
        saved = insert_reading(server_id, restart_reading, db_path=db_path)
        return jsonify({
            "server": server,
            "reading": saved,
            "message": f"Server {server['name']} restarted.",
        })

    return app


if __name__ == "__main__":
    app = create_app()
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", 5001))
    app.run(debug=True, host=host, port=port)
