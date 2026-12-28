"""
Database helper module for ServerVista.

Handles SQLite connections, schema initialization, CRUD queries,
downsampled history lookups, and data retention cleanup.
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
    """
    Open a SQLite connection with foreign keys enabled and dict-like rows.

    Using sqlite3.Row lets us access columns by name (e.g., row["cpu_percent"])
    instead of fragile numeric indexes.
    """
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(
    db_path: Path | str = DEFAULT_DB_PATH,
    schema_path: Path | str = DEFAULT_SCHEMA_PATH,
) -> None:
    """Create the instance directory if needed and initialize tables + seed data."""
    db_file = Path(db_path)
    db_file.parent.mkdir(parents=True, exist_ok=True)

    schema_sql = Path(schema_path).read_text(encoding="utf-8")
    with get_connection(db_file) as conn:
        conn.executescript(schema_sql)


def list_servers(db_path: Path | str = DEFAULT_DB_PATH) -> list[dict]:
    """Return all servers ordered by ID."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, name, scenario, created_at FROM servers ORDER BY id ASC;"
        ).fetchall()
    return [dict(row) for row in rows]


def get_server(server_id: int, db_path: Path | str = DEFAULT_DB_PATH) -> dict | None:
    """Return a single server by ID, or None if not found."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, name, scenario, created_at FROM servers WHERE id = ?;",
            (server_id,),
        ).fetchone()
    return dict(row) if row else None


def create_server(
    name: str,
    scenario: str = "Normal",
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict:
    """Insert a new fictional server and return its record."""
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO servers (name, scenario, created_at) VALUES (?, ?, ?);",
            (name, scenario, utc_now_iso()),
        )
        conn.commit()
        server_id = cursor.lastrowid
    return get_server(server_id, db_path=db_path)


def delete_server(server_id: int, db_path: Path | str = DEFAULT_DB_PATH) -> bool:
    """Delete a server (and its readings via CASCADE). Returns True if deleted."""
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "DELETE FROM servers WHERE id = ?;",
            (server_id,),
        )
        conn.commit()
    return cursor.rowcount > 0


def list_scenarios(db_path: Path | str = DEFAULT_DB_PATH) -> list[dict]:
    """Return all available simulation scenarios."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT name, description FROM scenarios ORDER BY rowid ASC;"
        ).fetchall()
    return [dict(row) for row in rows]


def scenario_exists(scenario_name: str, db_path: Path | str = DEFAULT_DB_PATH) -> bool:
    """Check whether a scenario name exists in the scenarios table."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT 1 FROM scenarios WHERE name = ?;",
            (scenario_name,),
        ).fetchone()
    return row is not None


def update_server_scenario(
    server_id: int,
    scenario_name: str,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict | None:
    """Update a server's active scenario and return the updated server dict."""
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE servers SET scenario = ? WHERE id = ?;",
            (scenario_name, server_id),
        )
        conn.commit()
    return get_server(server_id, db_path=db_path)


def insert_reading(
    server_id: int,
    reading: dict,
    timestamp: str | None = None,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict:
    """Insert a metric reading for a server and return the stored record."""
    ts = timestamp or utc_now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO readings (
                server_id, timestamp, cpu_percent, ram_percent,
                storage_percent, response_time_ms, uptime_seconds
            ) VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (
                server_id,
                ts,
                reading["cpu_percent"],
                reading["ram_percent"],
                reading["storage_percent"],
                reading["response_time_ms"],
                reading["uptime_seconds"],
            ),
        )
        conn.commit()
        reading_id = cursor.lastrowid
        row = conn.execute(
            """
            SELECT id, server_id, timestamp, cpu_percent, ram_percent,
                   storage_percent, response_time_ms, uptime_seconds
            FROM readings WHERE id = ?;
            """,
            (reading_id,),
        ).fetchone()
    return dict(row)


def get_latest_reading(
    server_id: int,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict | None:
    """Return the most recent reading for a server, or None if none exist."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT id, server_id, timestamp, cpu_percent, ram_percent,
                   storage_percent, response_time_ms, uptime_seconds
            FROM readings
            WHERE server_id = ?
            ORDER BY timestamp DESC, id DESC
            LIMIT 1;
            """,
            (server_id,),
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
    server_id: int,
    since_iso: str,
    max_points: int = 180,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> list[dict]:
    """Return ordered historical readings since `since_iso`, capped at `max_points`."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, server_id, timestamp, cpu_percent, ram_percent,
                   storage_percent, response_time_ms, uptime_seconds
            FROM readings
            WHERE server_id = ? AND timestamp >= ?
            ORDER BY timestamp ASC, id ASC;
            """,
            (server_id, since_iso),
        ).fetchall()
    records = [dict(row) for row in rows]
    return _downsample(records, max_points)


def prune_old_readings(
    retention_hours: int = 24,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> int:
    """Delete readings older than `retention_hours` and return the number removed."""
    cutoff_iso = utc_ago_iso(retention_hours * 60)
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "DELETE FROM readings WHERE timestamp < ?;",
            (cutoff_iso,),
        )
        conn.commit()
    return cursor.rowcount
