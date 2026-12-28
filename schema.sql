-- ServerVista SQLite Database Schema (Real System Telemetry)
-- All timestamps are stored in UTC using ISO-8601 format (YYYY-MM-DDTHH:MM:SSZ).
-- Uses a dedicated `system_readings` table so any legacy simulated tables
-- in an existing database are preserved untouched.

CREATE TABLE IF NOT EXISTS system_readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    hostname TEXT NOT NULL,
    cpu_percent REAL,
    ram_percent REAL,
    ram_used_bytes INTEGER,
    ram_available_bytes INTEGER,
    ram_total_bytes INTEGER,
    disk_percent REAL,
    disk_used_bytes INTEGER,
    disk_total_bytes INTEGER,
    uptime_seconds INTEGER,
    response_time_ms REAL
);

CREATE INDEX IF NOT EXISTS idx_system_readings_time
    ON system_readings (timestamp);
