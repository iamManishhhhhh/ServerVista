"""Account-scoped device ingestion and history for the hosted ServerVista app."""
import csv
import hashlib
import io
import json
import math
import os
import secrets
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from flask import Response, current_app, jsonify, request

DEVICE_RANGES = {"15m": "15 minutes", "1h": "1 hour", "24h": "24 hours"}
MAX_NAME_LENGTH = 80
MAX_DEVICES_PER_USER = 1
HEARTBEAT_SECONDS = 15
OFFLINE_AFTER_SECONDS = HEARTBEAT_SECONDS * 3


def calculate_availability(sample_times, created_at, now):
    """Estimate online time from 15-second readings, capped at a 45-second gap."""
    window_start = max(created_at, now - timedelta(hours=24))
    window_seconds = max(0.0, (now - window_start).total_seconds())
    samples = sorted(t for t in sample_times if window_start <= t <= now)
    online_seconds = 0.0
    for index, sampled_at in enumerate(samples):
        next_at = samples[index + 1] if index + 1 < len(samples) else now
        online_until = min(next_at, sampled_at + timedelta(seconds=OFFLINE_AFTER_SECONDS), now)
        online_seconds += max(0.0, (online_until - sampled_at).total_seconds())
    uptime_percent = (online_seconds / window_seconds * 100) if window_seconds else 0.0
    return {
        "uptime_percent": round(min(100.0, uptime_percent), 2),
        "online_seconds": round(online_seconds),
        "window_seconds": round(window_seconds),
    }


def register_cloud_routes(app, connect_database):
    """Register account and agent APIs on the existing Flask application."""
    device_schema_ready = False

    def auth_config():
        base_url = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
        public_key = os.environ.get("SUPABASE_ANON_KEY", "").strip()
        return base_url, public_key

    @lru_cache(maxsize=1)
    def jwks_client():
        import jwt

        base_url, _ = auth_config()
        return jwt.PyJWKClient(f"{base_url}/auth/v1/.well-known/jwks.json",
                               cache_keys=True, timeout=5)

    def user_id_from_supabase(token, base_url, public_key):
        if not public_key:
            return None
        auth_request = urllib.request.Request(
            f"{base_url}/auth/v1/user",
            headers={"apikey": public_key, "Authorization": f"Bearer {token}"},
        )
        try:
            with urllib.request.urlopen(auth_request, timeout=5) as response:
                user = json.loads(response.read().decode("utf-8"))
            subject = user.get("id") if isinstance(user, dict) else None
            return str(uuid.UUID(subject)) if subject else None
        except Exception:
            return None

    def current_user_id():
        header = request.headers.get("Authorization", "")
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token:
            return None
        base_url, public_key = auth_config()
        jwt_secret = os.environ.get("SUPABASE_JWT_SECRET", "").strip()
        if not base_url or (not jwt_secret and not public_key):
            return None
        try:
            import jwt

            issuer = f"{base_url}/auth/v1"
            algorithm = jwt.get_unverified_header(token).get("alg")
            if algorithm == "HS256" and jwt_secret:
                claims = jwt.decode(token, jwt_secret, algorithms=["HS256"],
                                    audience="authenticated", issuer=issuer)
            elif algorithm in {"ES256", "ES384", "ES512", "RS256", "RS384", "RS512", "EdDSA"}:
                key = jwks_client().get_signing_key_from_jwt(token).key
                claims = jwt.decode(token, key, algorithms=[algorithm],
                                    audience="authenticated", issuer=issuer)
            else:
                raise ValueError("Unsupported hosted account token algorithm")
            subject = claims.get("sub")
            if subject:
                return str(uuid.UUID(subject))
        except Exception:
            current_app.logger.info("Local hosted account token verification failed; checking Supabase Auth")
        return user_id_from_supabase(token, base_url, public_key)

    def require_account():
        user_id = current_user_id()
        if not user_id:
            return None, (jsonify(error="Sign in to access your devices."), 401)
        return user_id, None

    def ensure_device_tables(connection):
        nonlocal device_schema_ready
        if device_schema_ready:
            return
        with connection.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS servervista_devices (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    token_hash TEXT NOT NULL UNIQUE,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    last_seen TIMESTAMPTZ,
                    revoked_at TIMESTAMPTZ,
                    monitoring_enabled BOOLEAN NOT NULL DEFAULT TRUE
                )
            """)
            cursor.execute("""
                ALTER TABLE servervista_devices
                ADD COLUMN IF NOT EXISTS monitoring_enabled BOOLEAN NOT NULL DEFAULT TRUE
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_servervista_devices_owner
                ON servervista_devices (owner_id, created_at DESC)
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS servervista_device_readings (
                    id BIGSERIAL PRIMARY KEY,
                    device_id TEXT NOT NULL REFERENCES servervista_devices(id),
                    sampled_at TIMESTAMPTZ NOT NULL,
                    hostname TEXT NOT NULL,
                    os_name TEXT,
                    cpu_percent DOUBLE PRECISION,
                    ram_percent DOUBLE PRECISION,
                    ram_used_bytes BIGINT,
                    ram_available_bytes BIGINT,
                    ram_total_bytes BIGINT,
                    disk_percent DOUBLE PRECISION,
                    disk_used_bytes BIGINT,
                    disk_total_bytes BIGINT,
                    uptime_seconds BIGINT,
                    response_time_ms DOUBLE PRECISION,
                    network_download_mbps DOUBLE PRECISION,
                    network_upload_mbps DOUBLE PRECISION,
                    network_bytes_received BIGINT,
                    network_bytes_sent BIGINT
                )
            """)
            cursor.execute("""
                ALTER TABLE servervista_device_readings
                ADD COLUMN IF NOT EXISTS network_download_mbps DOUBLE PRECISION,
                ADD COLUMN IF NOT EXISTS network_upload_mbps DOUBLE PRECISION,
                ADD COLUMN IF NOT EXISTS network_bytes_received BIGINT,
                ADD COLUMN IF NOT EXISTS network_bytes_sent BIGINT
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_servervista_device_readings_time
                ON servervista_device_readings (device_id, sampled_at DESC)
            """)
        connection.commit()
        device_schema_ready = True

    def owned_device(connection, device_id, user_id):
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT id, name, created_at, last_seen, revoked_at, monitoring_enabled
                FROM servervista_devices WHERE id = %s AND owner_id = %s
            """, (device_id, user_id))
            return cursor.fetchone()

    @app.get("/api/account/config")
    def account_config():
        base_url, public_key = auth_config()
        configured = bool(base_url and public_key and os.environ.get("DATABASE_URL"))
        response = jsonify(configured=configured,
                           supabase_url=base_url if configured else None,
                           supabase_anon_key=public_key if configured else None)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/account/devices")
    def list_devices():
        user_id, error = require_account()
        if error:
            return error
        try:
            with connect_database() as connection:
                ensure_device_tables(connection)
                with connection.cursor() as cursor:
                    cursor.execute("""
                        SELECT id, name, created_at, last_seen, revoked_at, monitoring_enabled
                        FROM servervista_devices WHERE owner_id = %s
                        ORDER BY created_at DESC
                    """, (user_id,))
                    rows = cursor.fetchall()
            items = [{"id": row[0], "name": row[1], "created_at": row[2].isoformat(),
                      "last_seen": row[3].isoformat() if row[3] else None,
                      "revoked": row[4] is not None, "monitoring_enabled": row[5]} for row in rows]
            return jsonify(devices=items)
        except Exception:
            current_app.logger.exception("Could not list the signed-in user's devices")
            return jsonify(error="Device storage is temporarily unavailable."), 503

    @app.post("/api/account/devices")
    def create_device():
        user_id, error = require_account()
        if error:
            return error
        body = request.get_json(silent=True)
        raw_name = body.get("name") if isinstance(body, dict) else None
        name = raw_name.strip() if isinstance(raw_name, str) else ""
        if not name or len(name) > MAX_NAME_LENGTH:
            return jsonify(error=f"Device name must be 1–{MAX_NAME_LENGTH} characters."), 400
        device_id = str(uuid.uuid4())
        device_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(device_token.encode("utf-8")).hexdigest()
        try:
            with connect_database() as connection:
                ensure_device_tables(connection)
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (user_id,))
                    cursor.execute("""
                        SELECT COUNT(*) FROM servervista_devices
                        WHERE owner_id = %s AND revoked_at IS NULL
                    """, (user_id,))
                    if cursor.fetchone()[0] >= MAX_DEVICES_PER_USER:
                        return jsonify(error="Only one computer can be connected at a time. Remove the current one before connecting another."), 409
                    cursor.execute("""
                        INSERT INTO servervista_devices (id, owner_id, name, token_hash)
                        VALUES (%s, %s, %s, %s)
                    """, (device_id, user_id, name, token_hash))
                connection.commit()
            response = jsonify(id=device_id, name=name, device_token=device_token)
            response.status_code = 201
            response.headers["Cache-Control"] = "no-store"
            return response
        except Exception:
            current_app.logger.exception("Could not enroll a device")
            return jsonify(error="Device enrollment is temporarily unavailable."), 503

    @app.delete("/api/account/devices/<device_id>")
    def revoke_device(device_id):
        user_id, error = require_account()
        if error:
            return error
        try:
            with connect_database() as connection:
                ensure_device_tables(connection)
                with connection.cursor() as cursor:
                    cursor.execute("""
                        UPDATE servervista_devices SET revoked_at = NOW()
                        WHERE id = %s AND owner_id = %s AND revoked_at IS NULL
                    """, (device_id, user_id))
                    changed = cursor.rowcount
                connection.commit()
            if not changed:
                return jsonify(error="Device not found or already revoked."), 404
            return jsonify(revoked=True)
        except Exception:
            current_app.logger.exception("Could not revoke a device")
            return jsonify(error="Device revocation is temporarily unavailable."), 503

    @app.patch("/api/account/devices/<device_id>/monitoring")
    def set_device_monitoring(device_id):
        user_id, error = require_account()
        if error:
            return error
        body = request.get_json(silent=True)
        enabled = body.get("enabled") if isinstance(body, dict) else None
        if not isinstance(enabled, bool):
            return jsonify(error="Monitoring state must be true or false."), 400
        try:
            with connect_database() as connection:
                ensure_device_tables(connection)
                with connection.cursor() as cursor:
                    cursor.execute("""
                        UPDATE servervista_devices SET monitoring_enabled = %s
                        WHERE id = %s AND owner_id = %s AND revoked_at IS NULL
                    """, (enabled, device_id, user_id))
                    changed = cursor.rowcount
                connection.commit()
            if not changed:
                return jsonify(error="Active device not found."), 404
            return jsonify(monitoring_enabled=enabled)
        except Exception:
            current_app.logger.exception("Could not update device monitoring state")
            return jsonify(error="Monitoring settings are temporarily unavailable."), 503

    @app.post("/api/agent/snapshot")
    def agent_snapshot():
        header = request.headers.get("Authorization", "")
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token:
            return jsonify(error="A device token is required."), 401
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify(error="A JSON reading is required."), 400
        hostname = body.get("hostname")
        if not isinstance(hostname, str) or not hostname.strip() or len(hostname) > 255:
            return jsonify(error="A valid hostname is required."), 400

        def number(key, minimum=0, maximum=None, integer=False):
            value = body.get(key)
            if value is None:
                return None
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(key)
            result = float(value)
            if integer and not result.is_integer():
                raise ValueError(key)
            if integer:
                result = int(result)
            if not math.isfinite(result) or result < minimum or (maximum is not None and result > maximum):
                raise ValueError(key)
            return result

        try:
            values = {
                "cpu_percent": number("cpu_percent", 0, 100),
                "ram_percent": number("ram_percent", 0, 100),
                "ram_used_bytes": number("ram_used_bytes", integer=True),
                "ram_available_bytes": number("ram_available_bytes", integer=True),
                "ram_total_bytes": number("ram_total_bytes", integer=True),
                "disk_percent": number("disk_percent", 0, 100),
                "disk_used_bytes": number("disk_used_bytes", integer=True),
                "disk_total_bytes": number("disk_total_bytes", integer=True),
                "network_download_mbps": number("network_download_mbps"),
                "network_upload_mbps": number("network_upload_mbps"),
                "network_bytes_received": number("network_bytes_received", integer=True),
                "network_bytes_sent": number("network_bytes_sent", integer=True),
                "uptime_seconds": number("uptime_seconds", integer=True),
                "response_time_ms": number("response_time_ms"),
            }
        except ValueError as exc:
            return jsonify(error=f"Invalid metric: {exc.args[0]}"), 400
        os_name = body.get("os")
        if os_name is not None and (not isinstance(os_name, str) or len(os_name) > 64):
            return jsonify(error="Invalid operating system name."), 400

        try:
            with connect_database() as connection:
                ensure_device_tables(connection)
                with connection.cursor() as cursor:
                    cursor.execute("""
                        SELECT id, last_seen, monitoring_enabled FROM servervista_devices
                        WHERE token_hash = %s AND revoked_at IS NULL FOR UPDATE
                    """, (token_hash,))
                    device = cursor.fetchone()
                    if device is None:
                        return jsonify(error="Device token is invalid or revoked."), 401
                    if not device[2]:
                        return jsonify(error="Monitoring is paused for this device."), 409
                    if device[1] and (datetime.now(timezone.utc) - device[1]).total_seconds() < 5:
                        return jsonify(error="Device is sending too frequently."), 429
                    sampled_at = datetime.now(timezone.utc)
                    cursor.execute("""
                        INSERT INTO servervista_device_readings (
                            device_id, sampled_at, hostname, os_name, cpu_percent,
                            ram_percent, ram_used_bytes, ram_available_bytes,
                            ram_total_bytes, disk_percent, disk_used_bytes,
                            disk_total_bytes, network_download_mbps,
                            network_upload_mbps, network_bytes_received,
                            network_bytes_sent, uptime_seconds, response_time_ms
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """, (device[0], sampled_at, hostname.strip(), os_name, *values.values()))
                    cursor.execute("UPDATE servervista_devices SET last_seen = %s WHERE id = %s",
                                   (sampled_at, device[0]))
                    cursor.execute("""
                        DELETE FROM servervista_device_readings
                        WHERE device_id = %s AND sampled_at < NOW() - INTERVAL '24 hours'
                    """, (device[0],))
                connection.commit()
            return jsonify(accepted=True, sampled_at=sampled_at.isoformat())
        except Exception:
            current_app.logger.exception("Could not store an opted-in device reading")
            return jsonify(error="Device history storage is temporarily unavailable."), 503

    @app.delete("/api/account/devices/<device_id>/history")
    def delete_device_history(device_id):
        user_id, error = require_account()
        if error:
            return error
        try:
            with connect_database() as connection:
                ensure_device_tables(connection)
                if owned_device(connection, device_id, user_id) is None:
                    return jsonify(error="Device not found."), 404
                with connection.cursor() as cursor:
                    cursor.execute("DELETE FROM servervista_device_readings WHERE device_id = %s",
                                   (device_id,))
                    deleted = cursor.rowcount
                connection.commit()
            return jsonify(deleted_count=deleted)
        except Exception:
            current_app.logger.exception("Could not delete device history")
            return jsonify(error="Device history could not be deleted right now."), 503

    @app.get("/api/account/devices/<device_id>/history")
    def device_history(device_id):
        user_id, error = require_account()
        if error:
            return error
        window = request.args.get("range", "15m")
        if window not in DEVICE_RANGES:
            return jsonify(error="Choose one of: 15m, 1h, 24h."), 400
        try:
            with connect_database() as connection:
                ensure_device_tables(connection)
                device = owned_device(connection, device_id, user_id)
                if device is None:
                    return jsonify(error="Device not found."), 404
                with connection.cursor() as cursor:
                    cursor.execute("""
                        WITH filtered AS (
                            SELECT sampled_at, cpu_percent, ram_percent, disk_percent,
                                   ram_used_bytes, ram_available_bytes, ram_total_bytes,
                                   disk_used_bytes, disk_total_bytes, uptime_seconds,
                                   response_time_ms, network_download_mbps, network_upload_mbps,
                                   network_bytes_received, network_bytes_sent,
                                   NTILE(180) OVER (ORDER BY sampled_at) AS bucket
                            FROM servervista_device_readings
                            WHERE device_id = %s AND sampled_at >= NOW() - %s::interval
                        )
                        SELECT (AVG(EXTRACT(EPOCH FROM sampled_at) * 1000))::BIGINT,
                               AVG(cpu_percent), AVG(ram_percent), AVG(disk_percent),
                               AVG(ram_used_bytes), AVG(ram_available_bytes), AVG(ram_total_bytes),
                               AVG(disk_used_bytes), AVG(disk_total_bytes), AVG(uptime_seconds),
                               AVG(response_time_ms), AVG(network_download_mbps),
                               AVG(network_upload_mbps), MAX(network_bytes_received),
                               MAX(network_bytes_sent)
                        FROM filtered GROUP BY bucket ORDER BY bucket
                    """, (device_id, DEVICE_RANGES[window]))
                    rows = cursor.fetchall()
                    cursor.execute("""
                        SELECT hostname, os_name FROM servervista_device_readings
                        WHERE device_id = %s AND sampled_at >= NOW() - %s::interval
                        ORDER BY sampled_at DESC LIMIT 1
                    """, (device_id, DEVICE_RANGES[window]))
                    identity = cursor.fetchone()
                    cursor.execute("""
                        SELECT sampled_at FROM servervista_device_readings
                        WHERE device_id = %s AND sampled_at >= NOW() - INTERVAL '24 hours'
                        ORDER BY sampled_at
                    """, (device_id,))
                    availability_samples = [row[0] for row in cursor.fetchall()]
                    summary_now = datetime.now(timezone.utc)
                    availability = calculate_availability(
                        availability_samples, device[2], summary_now
                    )
            readings = [{"timestamp": row[0], "cpu_percent": float(row[1]) if row[1] is not None else None,
                         "ram_percent": float(row[2]) if row[2] is not None else None,
                         "disk_percent": float(row[3]) if row[3] is not None else None,
                         "ram_used_bytes": round(row[4]) if row[4] is not None else None,
                         "ram_available_bytes": round(row[5]) if row[5] is not None else None,
                         "ram_total_bytes": round(row[6]) if row[6] is not None else None,
                         "disk_used_bytes": round(row[7]) if row[7] is not None else None,
                         "disk_total_bytes": round(row[8]) if row[8] is not None else None,
                         "uptime_seconds": round(row[9]) if row[9] is not None else None,
                         "response_time_ms": float(row[10]) if row[10] is not None else None,
                         "network_download_mbps": float(row[11]) if row[11] is not None else None,
                         "network_upload_mbps": float(row[12]) if row[12] is not None else None,
                         "network_bytes_received": round(row[13]) if row[13] is not None else None,
                         "network_bytes_sent": round(row[14]) if row[14] is not None else None}
                        for row in rows]
            response = jsonify(readings=readings, range=window,
                               hostname=identity[0] if identity else None,
                               os_name=identity[1] if identity else None,
                               availability=availability)
            response.headers["Cache-Control"] = "no-store"
            return response
        except Exception:
            current_app.logger.exception("Could not load device history")
            return jsonify(error="Device history is temporarily unavailable."), 503

    @app.get("/api/account/devices/<device_id>/history/export")
    def export_device_history(device_id):
        user_id, error = require_account()
        if error:
            return error
        window = request.args.get("range", "15m")
        if window not in DEVICE_RANGES:
            return jsonify(error="Choose one of: 15m, 1h, 24h."), 400
        try:
            with connect_database() as connection:
                ensure_device_tables(connection)
                if owned_device(connection, device_id, user_id) is None:
                    return jsonify(error="Device not found."), 404
                with connection.cursor() as cursor:
                    cursor.execute("""
                        SELECT sampled_at, hostname, os_name, cpu_percent, ram_percent,
                               ram_used_bytes, ram_available_bytes, ram_total_bytes,
                               disk_percent, disk_used_bytes, disk_total_bytes,
                               uptime_seconds, response_time_ms, network_download_mbps,
                               network_upload_mbps, network_bytes_received, network_bytes_sent
                        FROM servervista_device_readings
                        WHERE device_id = %s AND sampled_at >= NOW() - %s::interval
                        ORDER BY sampled_at
                    """, (device_id, DEVICE_RANGES[window]))
                    rows = cursor.fetchall()
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(["timestamp_utc", "hostname", "os", "cpu_percent", "ram_percent",
                             "ram_used_bytes", "ram_available_bytes", "ram_total_bytes",
                             "disk_percent", "disk_used_bytes", "disk_total_bytes",
                             "uptime_seconds", "response_time_ms", "network_download_mbps",
                             "network_upload_mbps", "network_bytes_received", "network_bytes_sent"])
            for row in rows:
                writer.writerow([row[0].astimezone(timezone.utc).isoformat(), *row[1:]])
            return Response(output.getvalue(), mimetype="text/csv", headers={
                "Content-Disposition": f"attachment; filename=servervista-{device_id}-{window}.csv",
                "Cache-Control": "no-store",
            })
        except Exception:
            current_app.logger.exception("Could not export device history")
            return jsonify(error="Device export is temporarily unavailable."), 503
