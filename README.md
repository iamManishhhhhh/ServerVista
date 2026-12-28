# ServerVista

**ServerVista** is a real-time local server performance monitoring dashboard built with **Python**, **Flask**, **SQLite**, **psutil**, **HTML/CSS/JavaScript**, and **Chart.js**.

It monitors the actual computer running ServerVista—no simulated numbers, no random data, and no fake hosts.

---

## Why ServerVista Exists

When learning full-stack development, it is easy to build dashboards backed by mock arrays. ServerVista bridges that gap by connecting a real OS telemetry collector (`psutil`) to a persistent SQLite time-series store, a Flask REST API, and a live polling frontend—all in a clean, readable codebase.

### Real-World Use Cases
- Monitoring a local development machine, home lab, or Raspberry Pi
- Watching CPU/RAM spikes while running builds, tests, or Docker containers
- Exporting local performance history (`15m`, `1h`, `24h`) to CSV for analysis

---

## Architecture & Data Flow

```text
┌─────────────────────────┐
│   Browser Dashboard     │  Chained 5s polling (/api/metrics & /api/history)
└───────────┬─────────────┘
            │ HTTP (JSON)
┌───────────▼─────────────┐
│     Flask REST API      │  app.py (routes + in-process /api/health timing)
└─────┬─────────────┬─────┘
      │             │
      ▼             ▼
┌───────────┐ ┌───────────┐
│ Collector │ │  SQLite   │  collector.py (psutil) & database.py (system_readings)
└───────────┘ └───────────┘
```

1. A single `MetricsCollector` daemon thread collects real metrics every **5 seconds** (configurable via `SERVERVISTA_COLLECTION_INTERVAL`) and writes them to `instance/servervista.db` with UTC timestamps.
2. All SQLite connections are explicitly closed after every query (`contextlib.closing`).
3. `/api/metrics` checks the age of the latest reading and flags it as `Live`, `Stale` (collection stopped), or `Disconnected` (API unreachable).
4. Retention cleanup runs periodically (every 60 ticks by default) to prune rows older than `24` hours (`SERVERVISTA_RETENTION_HOURS`), and `/api/history` uses SQLite `ROW_NUMBER()` sampling to cap chart payloads at `180` points.

---

## Technology Stack

- **Backend**: Python 3.10+, Flask 3.x
- **System Telemetry**: `psutil`
- **Database**: SQLite (`instance/servervista.db`)
- **Frontend**: HTML5, CSS3 (Dark Navy / Cyan / Purple), Vanilla JavaScript, Chart.js 4.x

---

## Installation & Startup

### 1. Clone the repository
```bash
git clone https://github.com/iamManishhhhhh/ServerVista.git
cd ServerVista
```

### 2. Create and activate a virtual environment
- **macOS / Linux**:
  ```bash
  python3 -m venv .venv
  source .venv/bin/activate
  ```
- **Windows (PowerShell)**:
  ```powershell
  python -m venv .venv
  .venv\Scripts\Activate.ps1
  ```

### 3. Install dependencies
```bash
pip install -r requirements.txt
```

### 4. Start ServerVista
```bash
python app.py
```

Open your browser to:
```text
http://127.0.0.1:5001
```
*(Defaults to port `5001` to avoid conflicting with macOS AirPlay Receiver on port `5000`. Override with `PORT=8000 python app.py`.)*

---

## API Endpoints & Example Responses

- **`GET /api/system`** — Machine hardware & OS metadata:
  ```json
  {
    "hostname": "Manishs-MacBook.local",
    "os": "Darwin",
    "os_release": "27.4.0",
    "architecture": "arm64",
    "cpu_cores_logical": 10,
    "cpu_cores_physical": 10,
    "disk_mount": "/"
  }
  ```

- **`GET /api/metrics`** — Latest reading + freshness status (`live` or `stale`):
  ```json
  {
    "age_seconds": 2.1,
    "is_stale": false,
    "status": "live",
    "reading": {
      "timestamp": "2026-12-28T18:00:00Z",
      "hostname": "Manishs-MacBook.local",
      "cpu_percent": 24.5,
      "ram_percent": 62.1,
      "ram_used_bytes": 10668400640,
      "ram_total_bytes": 17179869184,
      "disk_percent": 26.4,
      "disk_used_bytes": 13844480000,
      "disk_total_bytes": 245107195904,
      "uptime_seconds": 10400,
      "response_time_ms": 0.78
    }
  }
  ```

- **`GET /api/history?range=15m|1h|24h`** — Ordered historical readings (capped at 180 points).
- **`GET /api/history/export?range=15m|1h|24h`** — Download historical readings as CSV.
- **`GET /api/health`** — Health check (`{"status": "ok"}`).

---

## Running Tests

```bash
pytest -v
```

Automated tests cover controlled-fixture collection, unavailable OS metrics (`None` handling), SQLite connection cleanup, collector lifecycle & duplicate prevention, fresh vs. stale detection, history filtering & downsampling, retention cleanup, and repeated polling.

---

## Docker Support

Build the image (`.dockerignore` excludes `.venv/`, `.git/`, and local `instance/` files):

```bash
docker build -t servervista .
```

Run with persistent SQLite storage mounted to `/app/instance`:

```bash
docker run -d -p 5001:5001 -v servervista_data:/app/instance --name servervista servervista
```

### Container vs. Host Measurement Note
Inside a Docker container, `psutil` reads the **container's** cgroup/namespace view (container CPU/memory limits, container overlay filesystem, and container/VM uptime) rather than the macOS/Windows host directly.

---

## Known Limitations

- **Single-process collector**: Designed for `python app.py` or `gunicorn -w 1`. Multiple worker processes would each spawn an in-process collector.
- **In-process response time**: `response_time_ms` uses `app.test_client().get("/api/health")`, which measures Flask routing and JSON serialization overhead rather than external network transit.
- **Chart.js CDN**: Charts load Chart.js from jsDelivr CDN; if offline, the metric cards continue updating and a clear fallback message appears in the chart area.

---

## Future Roadmap

- Per-core CPU utilization breakdown
- Top resource-consuming processes table
- Disk I/O and network throughput rates
- Custom history date/time ranges
- Configurable threshold alerts

---

## Troubleshooting

- **`ModuleNotFoundError: No module named 'psutil'`**: Ensure `.venv` is activated and run `pip install -r requirements.txt`.
- **Dashboard shows `Stale`**: The background collector stopped or paused; restart `python app.py`.
- **Charts show "Collecting real telemetry..."**: Wait ~10 seconds after first launch so at least 2 real readings exist.

## Single-process deployment

For a production-style local runtime, run:

```bash
python serve.py
```

This starts Waitress on `127.0.0.1:5001` by default. Set `HOST` and `PORT` to
override the listener. Use one ServerVista process per SQLite database because
the collector runs inside that process. `python app.py` remains available for
local development.

Docker uses the same server. To persist readings across container replacement:

```bash
docker build -t servervista .
docker run --rm -p 127.0.0.1:5001:5001 -v servervista-data:/app/instance servervista
```

CSV export streams all readings in the selected window. Chart responses use
downsampling and retain the first and last reading when the point limit is at
least two. For deployments beyond a single local process, move collection to a
separate service and plan database capacity and operational monitoring.


The `/api/health` endpoint confirms the app can respond. The `/api/ready`
endpoint returns HTTP 503 when the latest reading is missing, stale or
unavailable. Docker uses readiness for its health check and reads the configured PORT.

Older databases gain a nullable RAM-available column on startup. Older readings retain NULL for that field.
