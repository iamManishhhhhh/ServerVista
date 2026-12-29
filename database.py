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
    """Open a SQLite connection with WAL mode and dict-like row access."""
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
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
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(system_readings)")}
            if "ram_available_bytes" not in columns:
                conn.execute("ALTER TABLE system_readings ADD COLUMN ram_available_bytes INTEGER")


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
                    ram_percent, ram_used_bytes, ram_available_bytes, ram_total_bytes,
                    disk_percent, disk_used_bytes, disk_total_bytes,
                    uptime_seconds, response_time_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    ts,
                    reading["hostname"],
                    reading.get("cpu_percent"),
                    reading.get("ram_percent"),
                    reading.get("ram_used_bytes"),
                    reading.get("ram_available_bytes"),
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
                   ram_percent, ram_used_bytes, ram_available_bytes, ram_total_bytes,
                   disk_percent, disk_used_bytes, disk_total_bytes,
                   uptime_seconds, response_time_ms
            FROM system_readings WHERE id = ?;
            """,
            (reading_id,),
        ).fetchone()
    return dict(row)


def get_latest_reading(db_path: Path | str = DEFAULT_DB_PATH) -> dict | None:
    """Return the most recently inserted system reading, or None if none exist."""
    with closing(get_connection(db_path)) as conn:
        row = conn.execute(
            """
            SELECT id, timestamp, hostname, cpu_percent,
                   ram_percent, ram_used_bytes, ram_available_bytes, ram_total_bytes,
                   disk_percent, disk_used_bytes, disk_total_bytes,
                   uptime_seconds, response_time_ms
            FROM system_readings
            ORDER BY id DESC
            LIMIT 1;
            """
        ).fetchone()
    return dict(row) if row else None


def get_privacy_settings(db_path: Path | str = DEFAULT_DB_PATH) -> dict:
    """Return the persisted user consent and monitoring pause settings."""
    with closing(get_connection(db_path)) as conn:
        row = conn.execute(
            "SELECT consent_status, monitoring_paused, updated_at FROM privacy_settings WHERE id = 1;"
        ).fetchone()
    if row is None:
        return {"consent_status": "pending", "monitoring_paused": False, "updated_at": utc_now_iso()}
    return {
        "consent_status": row["consent_status"],
        "monitoring_paused": bool(row["monitoring_paused"]),
        "updated_at": row["updated_at"],
    }


def update_privacy_settings(
    consent_status: str | None = None,
    monitoring_paused: bool | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict:
    """Update user consent or pause state and return the saved settings."""
    current = get_privacy_settings(db_path=db_path)
    new_consent = consent_status if consent_status is not None else current["consent_status"]
    new_paused = int(monitoring_paused) if monitoring_paused is not None else int(current["monitoring_paused"])
    now_ts = utc_now_iso()

    with closing(get_connection(db_path)) as conn:
        with conn:
            conn.execute(
                """
                UPDATE privacy_settings
                SET consent_status = ?, monitoring_paused = ?, updated_at = ?
                WHERE id = 1;
                """,
                (new_consent, new_paused, now_ts),
            )
    return get_privacy_settings(db_path=db_path)


def delete_all_readings(db_path: Path | str = DEFAULT_DB_PATH) -> int:
    """Delete all stored telemetry readings and return the count removed."""
    with closing(get_connection(db_path)) as conn:
        with conn:
            cursor = conn.execute("DELETE FROM system_readings;")
    return cursor.rowcount


def get_history_readings(
    since_iso: str,
    max_points: int = 180,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> list[dict]:
    """Return evenly sampled readings, including both endpoints when possible."""
    if isinstance(max_points, bool) or not isinstance(max_points, int) or max_points < 1:
        raise ValueError("max_points must be a positive integer")

    # One query gives a consistent count and ordering even while collection continues.
    # Integer bucket transitions select exactly min(count, max_points) rows.
    with closing(get_connection(db_path)) as conn:
        rows = conn.execute(
            """
            WITH numbered AS (
                SELECT id, timestamp, hostname, cpu_percent,
                       ram_percent, ram_used_bytes, ram_available_bytes, ram_total_bytes,
                       disk_percent, disk_used_bytes, disk_total_bytes,
                       uptime_seconds, response_time_ms,
                       ROW_NUMBER() OVER (ORDER BY timestamp ASC, id ASC) AS rn,
                       COUNT(*) OVER () AS total
                FROM system_readings WHERE timestamp >= ?
            )
            SELECT id, timestamp, hostname, cpu_percent,
                   ram_percent, ram_used_bytes, ram_available_bytes, ram_total_bytes,
                   disk_percent, disk_used_bytes, disk_total_bytes,
                   uptime_seconds, response_time_ms
            FROM numbered
            WHERE total <= ?
               OR (? = 1 AND rn = total)
               OR (? > 1 AND (
                   rn = 1 OR
                   ((rn - 1) * (? - 1) / (total - 1)) >
                   ((rn - 2) * (? - 1) / (total - 1))
               ))
            ORDER BY timestamp ASC, id ASC
            """,
            (since_iso, max_points, max_points, max_points, max_points, max_points),
        ).fetchall()
    return [dict(row) for row in rows]


def iter_history_readings(since_iso: str, db_path: Path | str = DEFAULT_DB_PATH):
    """Stream every reading in chronological order for lossless exports."""
    with closing(get_connection(db_path)) as conn:
        cursor = conn.execute(
            """
            SELECT id, timestamp, hostname, cpu_percent,
                   ram_percent, ram_used_bytes, ram_available_bytes, ram_total_bytes,
                   disk_percent, disk_used_bytes, disk_total_bytes,
                   uptime_seconds, response_time_ms
            FROM system_readings WHERE timestamp >= ?
            ORDER BY timestamp ASC, id ASC
            """,
            (since_iso,),
        )
        for row in cursor:
            yield dict(row)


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
