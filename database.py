"""
Database helper module for ServerVista.

Handles SQLite connections, schema initialization, storing real system
telemetry readings, SQL-bucketed history queries, and data retention cleanup.

Note on SQLite connections:
In Python's `sqlite3`, `with conn:` manages transactions (commit/rollback)
but does NOT close the underlying file descriptor. Every helper here uses
`contextlib.closing(get_connection(...))` so connections are always closed
immediately, even if an exception occurs.
"""

from contextlib import closing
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


def parse_utc_iso(timestamp: str) -> datetime:
    """Parse a UTC ISO-8601 string (`YYYY-MM-DDTHH:MM:SSZ`) into a datetime."""
    return datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def get_connection(db_path: Path | str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open a SQLite connection with dict-like row access."""
    conn = sqlite3.connect(str(db_path), timeout=5.0)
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
    with closing(get_connection(db_file)) as conn:
        with conn:
            conn.executescript(schema_sql)


def insert_reading(
    reading: dict,
    timestamp: str | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict:
    """Insert a real system reading and return the stored record."""
    ts = timestamp or utc_now_iso()
    with closing(get_connection(db_path)) as conn:
        with conn:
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
    with closing(get_connection(db_path)) as conn:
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


def get_history_readings(
    since_iso: str,
    max_points: int = 180,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> list[dict]:
    """
    Return ordered historical readings since `since_iso`, capped at `max_points`.

    Uses SQLite `ROW_NUMBER()` sampling so large 24h histories are downsampled
    inside SQLite without loading thousands of unused rows into Python memory.
    Always preserves the first and last points in the window.
    """
    with closing(get_connection(db_path)) as conn:
        total_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM system_readings WHERE timestamp >= ?;",
            (since_iso,),
        ).fetchone()
        total = int(total_row["cnt"])

        if total == 0:
            return []

        if total <= max_points or max_points < 2:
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
            return [dict(row) for row in rows]

        step = max(1, (total - 1) // (max_points - 1))
        rows = conn.execute(
            """
            WITH numbered AS (
                SELECT id, timestamp, hostname, cpu_percent,
                       ram_percent, ram_used_bytes, ram_total_bytes,
                       disk_percent, disk_used_bytes, disk_total_bytes,
                       uptime_seconds, response_time_ms,
                       ROW_NUMBER() OVER (ORDER BY timestamp ASC, id ASC) AS rn
                FROM system_readings
                WHERE timestamp >= ?
            )
            SELECT id, timestamp, hostname, cpu_percent,
                   ram_percent, ram_used_bytes, ram_total_bytes,
                   disk_percent, disk_used_bytes, disk_total_bytes,
                   uptime_seconds, response_time_ms
            FROM numbered
            WHERE rn = 1 OR rn = ? OR ((rn - 1) % ?) = 0
            ORDER BY timestamp ASC, id ASC
            LIMIT ?;
            """,
            (since_iso, total, step, max_points),
        ).fetchall()
    return [dict(row) for row in rows]


def prune_old_readings(
    retention_hours: int = 24,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> int:
    """Delete readings older than `retention_hours` and return the count removed."""
    cutoff_iso = utc_ago_iso(retention_hours * 60)
    with closing(get_connection(db_path)) as conn:
        with conn:
            cursor = conn.execute(
                "DELETE FROM system_readings WHERE timestamp < ?;",
                (cutoff_iso,),
            )
    return cursor.rowcount
