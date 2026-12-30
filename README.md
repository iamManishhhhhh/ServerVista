# ServerVista

[Live ServerVista](https://servervista.vercel.app/) · [Hosted version and limitations](vercel-demo/README.md)

![ServerVista Matrix-themed dashboard](docs/dashboard.jpg)

[Watch the 52-second demo](docs/ServerVista-Portfolio-Demo.mp4) · [Portfolio demo script and interview notes](docs/portfolio-demo.md)

**ServerVista** is a real-time local server performance monitoring dashboard built with **Python**, **Flask**, **SQLite**, **psutil**, **HTML/CSS/JavaScript**, and **Chart.js**.

It monitors the actual computer running ServerVista—no simulated numbers, no random data, and no fake hosts.

---

## Hosted dashboard on Vercel

The [live dashboard](https://servervista.vercel.app/) samples the Python function
handling each request after the visitor enables monitoring. With its PostgreSQL
connection configured, it saves shared readings for the 15m, 1h and 24h history
filters and exports the selected range as CSV. The hosted demo keeps a rolling
24 hours of readings and limits writes across visitors.

The Matrix rain is decorative. Its On/Off setting is saved in browser storage,
and the animation respects the system's reduced-motion preference.

The hosted version measures the Vercel function, not the visitor's computer.
Visitors who enable monitoring contribute readings to a shared chart that is
visible to anyone with the public link. Requests may reach different function
instances. Its database setup and hosted limitations are documented in
[`vercel-demo/README.md`](vercel-demo/README.md). For continuous monitoring of
your own computer, use the full local application below.

Run the hosted frontend tests from `vercel-demo` with:

```bash
node --test tests/frontend.test.cjs
```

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

**Development mode (Flask reloader):**
```bash
python app.py
```

**Production-style local server (Waitress):**
```bash
waitress-serve --host=127.0.0.1 --port=5001 --threads=4 wsgi:app
```

Open your browser to:
```text
http://127.0.0.1:5001
```
*(Defaults to port `5001` to avoid conflicting with macOS AirPlay Receiver on port `5000`. Override with `PORT=8000 python app.py` or `--port=8000` for Waitress.)*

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
- **`GET /api/health`** — Liveness check (`{"status": "ok"}`).
- **`GET /api/ready`** — Readiness check verifying SQLite access and fresh readings (`{"status": "ready"}`, or `503` if stale/unavailable).

---

## Consent & Privacy Controls

ServerVista requires explicit user consent before collecting or storing any system metrics:

- **First-Run Consent**: On first launch, a welcome screen explains what is collected, why, where it is stored (`instance/servervista.db`), and the 24-hour retention policy. No telemetry is collected until you click **Allow Monitoring**.
- **Privacy Settings Panel**: Click **Privacy** in the top bar anytime to:
  - **Pause / Resume Monitoring** (immediately stops/starts the background collector)
  - **Change Consent** (**Allow Monitoring** or **Decline**)
  - **Delete All History** or **Pause & Delete** (with confirmation)
  - **Toggle Matrix Rain** (subtle background animation, respects `prefers-reduced-motion`)
  - **Inspect** collected data categories and local storage/retention settings

---

## Running Tests

```bash
pytest -v
```

Latest verified run: **25 passed in 1.50s** (`tests/test_api.py` and `tests/test_collector.py`).

Automated tests cover controlled-fixture collection, unavailable OS metrics (`None` handling), SQLite connection cleanup, collector lifecycle & duplicate prevention, fresh vs. stale detection, `/api/ready`, history filtering & SQL downsampling, CSV export, retention cleanup, and repeated polling.

### Sustained Local Verification (Waitress)
- **Server**: `waitress-serve --host=127.0.0.1 --port=5001 --threads=4 wsgi:app`
- **Duration**: `25.1s` (5+ real collection cycles)
- **Memory (RSS)**: `28.05 MB -> 25.33 MB`
- **Open File Descriptors**: `12 -> 12` (zero leaked connections)
- **Threads**: `6 -> 6` (single background collector)

---

## Docker Support

The `Dockerfile` uses `waitress-serve` on port `5001`, and `.dockerignore` excludes `.venv/`, `.git/`, and local `instance/` files.

Build the image:

```bash
docker build -t servervista .
```

Run with persistent SQLite storage mounted to `/app/instance`:

```bash
docker run -d -p 5001:5001 -v servervista_data:/app/instance --name servervista servervista
```

*(Note: Docker build/run verification is currently pending because `docker` is not installed in the local Mac environment.)*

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
docker run --rm -p 127.0.0.1:5001:5001 \
  -e SERVERVISTA_ACCESS_PASSWORD='replace-with-a-long-random-password' \
  -v servervista-data:/app/instance servervista
```

The container requires `SERVERVISTA_ACCESS_PASSWORD` and protects the dashboard,
telemetry APIs, and controls with HTTP Basic authentication (username defaults to
`servervista`; set `SERVERVISTA_ACCESS_USERNAME` to change it). The required
password must be at least 16 characters. The process health
endpoint remains available for container health checks. For any deployment that
can be reached beyond the machine, put it behind HTTPS; Basic authentication does
not encrypt traffic by itself. `serve.py` refuses non-local listeners without a
password. For a WSGI server, set `SERVERVISTA_REQUIRE_AUTH=1` and
`SERVERVISTA_ACCESS_PASSWORD` before importing `wsgi:app`.

CSV export streams all readings in the selected window. Chart responses use
downsampling and retain the first and last reading when the point limit is at
least two. For deployments beyond a single local process, move collection to a
separate service and plan database capacity and operational monitoring.


The `/api/health` endpoint confirms the app can respond. The `/api/ready`
endpoint returns HTTP 503 when the latest reading is missing, stale or
unavailable. Docker uses readiness for its health check and reads the configured PORT.

Older databases gain a nullable RAM-available column on startup. Older readings retain NULL for that field.
