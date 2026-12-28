-- ServerVista SQLite Database Schema
-- All timestamps are stored in UTC using ISO-8601 format (YYYY-MM-DDTHH:MM:SSZ).

PRAGMA foreign_keys = ON;

-- 1. Scenarios table: defines the simulation modes a server can run in.
CREATE TABLE IF NOT EXISTS scenarios (
    name TEXT PRIMARY KEY,
    description TEXT NOT NULL
);

-- 2. Servers table: stores our fictional local servers.
CREATE TABLE IF NOT EXISTS servers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    scenario TEXT NOT NULL DEFAULT 'Normal',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    FOREIGN KEY (scenario) REFERENCES scenarios (name)
);

-- 3. Readings table: stores time-series performance snapshots for each server.
CREATE TABLE IF NOT EXISTS readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER NOT NULL,
    timestamp TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    cpu_percent REAL NOT NULL,
    ram_percent REAL NOT NULL,
    storage_percent REAL NOT NULL,
    response_time_ms REAL NOT NULL,
    uptime_seconds INTEGER NOT NULL,
    FOREIGN KEY (server_id) REFERENCES servers (id) ON DELETE CASCADE
);

-- Index for fast historical lookups by server and time window.
CREATE INDEX IF NOT EXISTS idx_readings_server_time
    ON readings (server_id, timestamp);

-- Seed default simulation scenarios.
INSERT OR IGNORE INTO scenarios (name, description) VALUES
    ('Normal', 'Healthy baseline operation with moderate CPU, RAM, and fast responses.'),
    ('High CPU', 'Heavy compute load pushing CPU usage between 75% and 96%.'),
    ('Memory pressure', 'High memory consumption pushing RAM usage between 80% and 97%.'),
    ('Slow responses', 'Network or database bottleneck causing 350ms to 900ms response times.'),
    ('Recovery', 'Gradually returning all metrics back toward normal operating ranges.');

-- Seed default fictional servers.
INSERT OR IGNORE INTO servers (name, scenario) VALUES
    ('web-prod-01', 'Normal'),
    ('api-gateway-02', 'Normal'),
    ('db-replica-01', 'Normal');
