"""ServerVista's opt-in Vercel runtime dashboard with 24-hour history."""
import csv
import io
import math
import os
import time
import zipfile
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

import psutil
from flask import Flask, Response, jsonify, render_template, request
from cloud import register_cloud_routes

app = Flask(__name__)
RANGES = {"15m": "15 minutes", "1h": "1 hour", "24h": "24 hours"}
SESSION_SAMPLES = deque(maxlen=5760)
_schema_ready = False
_last_cleanup = 0.0


def database_url():
    return os.environ.get("DATABASE_URL", "").strip()


def connect_database():
    """Open a short-lived Postgres connection for this serverless request."""
    import psycopg

    url = database_url()
    if not url:
        raise RuntimeError("DATABASE_URL is not configured")
    return psycopg.connect(url, connect_timeout=5)


def ensure_schema(connection):
    global _schema_ready
    if _schema_ready:
        return
    with connection.cursor() as cursor:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS servervista_readings (
                id BIGSERIAL PRIMARY KEY,
                sampled_at TIMESTAMPTZ NOT NULL,
                cpu_percent DOUBLE PRECISION,
                memory_mib DOUBLE PRECISION,
                uptime_seconds BIGINT,
                sample_ms DOUBLE PRECISION
            )
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_servervista_readings_sampled_at
            ON servervista_readings (sampled_at)
        """)
    connection.commit()
    _schema_ready = True


def save_reading(values):
    global _last_cleanup
    with connect_database() as connection:
        ensure_schema(connection)
        with connection.cursor() as cursor:
            # Coordinate warm instances so public visitors cannot multiply writes.
            cursor.execute("SELECT pg_advisory_xact_lock(730241105)")
            cursor.execute("""
                SELECT EXISTS (
                    SELECT 1 FROM servervista_readings
                    WHERE sampled_at >= NOW() - INTERVAL '10 seconds'
                )
            """)
            already_sampled = cursor.fetchone()[0]
            if already_sampled:
                return False
            cursor.execute("""
                INSERT INTO servervista_readings
                    (sampled_at, cpu_percent, memory_mib, uptime_seconds, sample_ms)
                VALUES (%s, %s, %s, %s, %s)
            """, (
                datetime.fromtimestamp(values["timestamp"] / 1000, timezone.utc),
                values["cpu_percent"], values["memory_mb"],
                values["uptime_seconds"], values["sample_ms"],
            ))
            now = time.monotonic()
            if now - _last_cleanup > 300:
                cursor.execute("""
                    DELETE FROM servervista_readings
                    WHERE sampled_at < NOW() - INTERVAL '24 hours'
                """)
                _last_cleanup = now
        connection.commit()
    return True


def range_readings(window):
    """Return at most 180 averaged chart points for a validated window."""
    with connect_database() as connection:
        ensure_schema(connection)
        with connection.cursor() as cursor:
            cursor.execute("""
                WITH filtered AS (
                    SELECT sampled_at, cpu_percent, memory_mib, uptime_seconds,
                           sample_ms,
                           NTILE(180) OVER (ORDER BY sampled_at) AS bucket
                    FROM servervista_readings
                    WHERE sampled_at >= NOW() - %s::interval
                )
                SELECT (AVG(EXTRACT(EPOCH FROM sampled_at) * 1000))::BIGINT,
                       AVG(cpu_percent), AVG(memory_mib),
                       AVG(uptime_seconds), AVG(sample_ms)
                FROM filtered
                GROUP BY bucket
                ORDER BY bucket
            """, (RANGES[window],))
            return [
                {"timestamp": row[0], "cpu_percent": row[1], "memory_mb": row[2],
                 "uptime_seconds": round(row[3]) if row[3] is not None else None,
                 "sample_ms": row[4]}
                for row in cursor.fetchall()
            ]


def export_readings(window):
    with connect_database() as connection:
        ensure_schema(connection)
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT sampled_at, cpu_percent, memory_mib, uptime_seconds, sample_ms
                FROM servervista_readings
                WHERE sampled_at >= NOW() - %s::interval
                ORDER BY sampled_at
            """, (RANGES[window],))
            return cursor.fetchall()


@app.get("/")
def index():
    # New visitors should land on the account flow before they can enroll devices.
    return render_template("devices.html")


@app.get("/runtime")
def runtime_demo():
    return render_template("index.html")


@app.get("/downloads/servervista-agent.zip")
def download_agent():
    """Package the cross-platform agent included in this deployment."""
    agent_root = Path(__file__).resolve().parent / "agent"
    if not (agent_root / "pyproject.toml").is_file():
        return jsonify(error="Agent package is unavailable in this deployment."), 503
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
        for source in agent_root.rglob("*"):
            if source.is_file() and "__pycache__" not in source.parts:
                bundle.write(source, source.relative_to(agent_root).as_posix())
    archive.seek(0)
    return Response(archive.getvalue(), mimetype="application/zip", headers={
        "Content-Disposition": 'attachment; filename="servervista-agent.zip"',
        "Cache-Control": "public, max-age=300",
    })


@app.get("/devices")
def devices_page():
    return render_template("devices.html")


@app.post("/api/snapshot")
def snapshot():
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or body.get("consent") is not True:
        return jsonify(error="Enable monitoring to request a snapshot."), 400
    start = time.perf_counter()
    process = psutil.Process(os.getpid())
    values = {"timestamp": int(time.time() * 1000)}
    try:
        cpu_percent = float(process.cpu_percent(interval=0.1))
        values["cpu_percent"] = (
            round(cpu_percent, 1)
            if math.isfinite(cpu_percent) and 0.0 <= cpu_percent <= 100.0
            else None
        )
    except (psutil.Error, OSError):
        values["cpu_percent"] = None
    try:
        values["memory_mb"] = round(process.memory_info().rss / (1024 ** 2), 2)
    except (psutil.Error, OSError):
        values["memory_mb"] = None
    try:
        values["uptime_seconds"] = max(0, int(time.time() - process.create_time()))
    except (psutil.Error, OSError):
        values["uptime_seconds"] = None
    values["sample_ms"] = round((time.perf_counter() - start) * 1000, 2)
    values["persisted"] = False
    values["storage_configured"] = bool(database_url())
    SESSION_SAMPLES.append(values.copy())
    try:
        values["persisted"] = save_reading(values)
    except Exception:
        app.logger.exception("Could not save the opted-in runtime reading")
        values["storage_configured"] = False
        values["storage_warning"] = "History storage is unavailable; this sample is session-only."
    response = jsonify(values)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/history")
def history():
    window = request.args.get("range", "15m")
    if window not in RANGES:
        return jsonify(error="Choose one of: 15m, 1h, 24h."), 400
    if not database_url():
        return jsonify(error="Persistent history storage is not configured.",
                       storage_configured=False, readings=[]), 503
    try:
        readings = range_readings(window)
    except Exception:
        app.logger.exception("Could not load persistent runtime history")
        return jsonify(error="History storage is temporarily unavailable.",
                       storage_configured=True, readings=[]), 503
    response = jsonify(readings=readings, range=window, storage_configured=True,
                       retention_hours=24)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/history/export")
def history_export():
    window = request.args.get("range", "15m")
    if window not in RANGES:
        return jsonify(error="Choose one of: 15m, 1h, 24h."), 400
    if not database_url():
        return jsonify(error="Persistent history storage is not configured."), 503
    try:
        readings = export_readings(window)
    except Exception:
        app.logger.exception("Could not export persistent runtime history")
        return jsonify(error="History storage is temporarily unavailable."), 503
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["timestamp_utc", "cpu_percent", "memory_mib", "uptime_seconds", "sample_ms"])
    for row in readings:
        writer.writerow([row[0].astimezone(timezone.utc).isoformat(), *row[1:]])
    return Response(output.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=servervista-{window}.csv",
                             "Cache-Control": "no-store"})


register_cloud_routes(app, connect_database)
