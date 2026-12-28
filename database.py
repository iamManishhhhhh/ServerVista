"""
Database helper module for ServerVista.

Handles SQLite connections, schema initialization, storing real system
telemetry readings, downsampled history queries, and data retention cleanup.
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = BASE_DIR / "instance" / "servervista.db"
DEFAULT_SCHEMA_PATH = BASE_DIR / "schema.sql"


def utc_now_iso() -> str:
    """Return the current UTC time formatted as an ISO-8601 string."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_ago_iso(minutes: int) -> str:
    """Return a UTC ISO-8601 timestamp `minutes` in the past."""
    past = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    return past.strftime("%Y-%m-%dT%H:%M:%SZ")


def get_connection(db_path: Path | str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open a SQLite connection with dict-like row access."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(
    db_path: Path | str = DEFAULT_DB_PATH,
    schema_path: Path | str = DEFAULT_SCHEMA_PATH,
) -> None:
    """Create the instance directory if needed and ensure tables exist."""
    db_file = Path(db_path)
    db_file.parent.mkdir(parents=True, exist_ok=True)

    schema_sql = Path(schema_path).read_text(encoding="utf-8")
    with get_connection(db_file) as conn:
        conn.executescript(schema_sql)


def insert_reading(
    reading: dict,
    timestamp: str | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict:
    """Insert a real system reading and return the stored record."""
    ts = timestamp or utc_now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO system_readings (
                timestamp, hostname, cpu_percent,
                ram_percent, ram_used_bytes, ram_total_bytes,
                disk_percent, disk_used_bytes, disk_total_bytes,
                uptime_seconds, response_time_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                ts,
                reading["hostname"],
                reading.get("cpu_percent"),
                reading.get("ram_percent"),
                reading.get("ram_used_bytes"),
                reading.get("ram_total_bytes"),
                reading.get("disk_percent"),
                reading.get("disk_used_bytes"),
                reading.get("disk_total_bytes"),
                reading.get("uptime_seconds"),
                reading.get("response_time_ms"),
            ),
        )
        conn.commit()
        reading_id = cursor.lastrowid
        row = conn.execute(
            """
            SELECT id, timestamp, hostname, cpu_percent,
                   ram_percent, ram_used_bytes, ram_total_bytes,
                   disk_percent, disk_used_bytes, disk_total_bytes,
                   uptime_seconds, response_time_ms
            FROM system_readings WHERE id = ?;
            """,
            (reading_id,),
        ).fetchone()
    return dict(row)


def get_latest_reading(db_path: Path | str = DEFAULT_DB_PATH) -> dict | None:
    """Return the most recent system reading, or None if no readings exist."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT id, timestamp, hostname, cpu_percent,
                   ram_percent, ram_used_bytes, ram_total_bytes,
                   disk_percent, disk_used_bytes, disk_total_bytes,
                   uptime_seconds, response_time_ms
            FROM system_readings
            ORDER BY timestamp DESC, id DESC
            LIMIT 1;
            """
        ).fetchone()
    return dict(row) if row else None


def _downsample(records: list[dict], max_points: int) -> list[dict]:
    """Reduce a list to at most `max_points` evenly spaced items, keeping endpoints."""
    if len(records) <= max_points or max_points < 2:
        return records

    step = (len(records) - 1) / (max_points - 1)
    indices = [round(i * step) for i in range(max_points)]
    return [records[idx] for idx in indices]


def get_history_readings(
    since_iso: str,
    max_points: int = 180,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> list[dict]:
    """Return ordered historical readings since `since_iso`, capped at `max_points`."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, timestamp, hostname, cpu_percent,
                   ram_percent, ram_used_bytes, ram_total_bytes,
                   disk_percent, disk_used_bytes, disk_total_bytes,
                   uptime_seconds, response_time_ms
            FROM system_readings
            WHERE timestamp >= ?
            ORDER BY timestamp ASC, id ASC;
            """,
            (since_iso,),
        ).fetchall()
    records = [dict(row) for row in rows]
    return _downsample(records, max_points)


def prune_old_readings(
    retention_hours: int = 24,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> int:
    """Delete readings older than `retention_hours` and return the count removed."""
    cutoff_iso = utc_ago_iso(retention_hours * 60)
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "DELETE FROM system_readings WHERE timestamp < ?;",
            (cutoff_iso,),
        )
        conn.commit()
    return cursor.rowcount
