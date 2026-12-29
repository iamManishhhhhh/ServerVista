-- ServerVista SQLite Database Schema (Real System Telemetry + Privacy Settings)
-- All timestamps are stored in UTC using ISO-8601 format (YYYY-MM-DDTHH:MM:SSZ).
-- Uses dedicated tables so existing databases upgrade cleanly without data loss.

CREATE TABLE IF NOT EXISTS system_readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    hostname TEXT NOT NULL,
    cpu_percent REAL,
    ram_percent REAL,
    ram_used_bytes INTEGER,
    ram_total_bytes INTEGER,
    disk_percent REAL,
    disk_used_bytes INTEGER,
    disk_total_bytes INTEGER,
    uptime_seconds INTEGER,
    response_time_ms REAL
);

CREATE INDEX IF NOT EXISTS idx_system_readings_time
    ON system_readings (timestamp);

CREATE TABLE IF NOT EXISTS privacy_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    consent_status TEXT NOT NULL DEFAULT 'pending',
    monitoring_paused INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

INSERT OR IGNORE INTO privacy_settings (id, consent_status, monitoring_paused)
VALUES (1, 'pending', 0);
