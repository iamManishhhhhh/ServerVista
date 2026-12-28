# ServerVista

**ServerVista** is a real-time local server performance monitoring dashboard built with **Python**, **Flask**, **SQLite**, **psutil**, **HTML/CSS/JavaScript**, and **Chart.js**.

It monitors the actual computer running ServerVista—no simulated numbers, no random data, and no fake hosts.

---

## What ServerVista Monitors

- **CPU Usage (%)**: Live processor utilization measured via `psutil.cpu_percent(interval=0.1)`
- **RAM Usage (% & GB)**: Actual memory utilization, used bytes, and total installed memory via `psutil.virtual_memory()`
- **Disk Usage (% & GB)**: Actual local filesystem usage and capacity (`/` on macOS/Linux, `C:\` on Windows) via `psutil.disk_usage()`
- **OS Uptime**: Time elapsed since the operating system last booted (`time.time() - psutil.boot_time()`)
- **Application Response Time (ms)**: Measured elapsed time (`time.perf_counter()`) for a local Flask request to `GET /api/health`

If any metric cannot be read from the OS, ServerVista stores `NULL` and displays `N/A` rather than inventing a value.

---

## Architecture & Data Flow

```text
┌─────────────────────────┐
│   Browser Dashboard     │  Polls /api/metrics & /api/history every 5s
└───────────┬─────────────┘
            │ HTTP (JSON)
┌───────────▼─────────────┐
│     Flask REST API      │  app.py (routes + /api/health timing)
└─────┬─────────────┬─────┘
      │             │
      ▼             ▼
┌───────────┐ ┌───────────┐
│ Collector │ │  SQLite   │  collector.py (psutil) & database.py (system_readings)
└───────────┘ └───────────┘
```

1. A single `MetricsCollector` daemon thread in `app.py` collects real metrics every **5 seconds** and writes them to `instance/servervista.db` with UTC timestamps.
2. Multiple open browser tabs all read from the same SQLite table without triggering duplicate collections.
3. Readings older than **24 hours** are pruned automatically (`RETENTION_HOURS = 24`), and chart responses are capped at **180 points** (`MAX_CHART_POINTS = 180`).

---

## Cross-Platform Compatibility

ServerVista runs on **macOS**, **Windows**, and **Linux** using `psutil` and `os.path.abspath(os.sep)` for root filesystem detection.

---

## Installation & Setup

1. **Navigate to the project directory**:
   ```bash
   cd ServerVista
   ```

2. **Create a virtual environment**:
   ```bash
   python3 -m venv .venv
   ```

3. **Activate the virtual environment**:
   - **macOS / Linux**:
     ```bash
     source .venv/bin/activate
     ```
   - **Windows (PowerShell)**:
     ```powershell
     .venv\Scripts\Activate.ps1
     ```

4. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

---

## Starting ServerVista

```bash
python app.py
```

Open your browser to:

```text
http://127.0.0.1:5001
```

*(Defaults to port `5001` to avoid conflicting with macOS AirPlay Receiver on port `5000`. Override with `PORT=8000 python app.py`.)*

---

## REST API Examples

- **Get machine hardware & OS metadata**:
  ```bash
  curl http://127.0.0.1:5001/api/system
  ```

- **Get latest live metrics**:
  ```bash
  curl http://127.0.0.1:5001/api/metrics
  ```

- **Get historical readings (`15m`, `1h`, or `24h`)**:
  ```bash
  curl "http://127.0.0.1:5001/api/history?range=15m"
  curl "http://127.0.0.1:5001/api/history?range=1h"
  curl "http://127.0.0.1:5001/api/history?range=24h"
  ```

- **Application health check**:
  ```bash
  curl http://127.0.0.1:5001/api/health
  ```

---

## Running Automated Tests

```bash
pytest -v
```

Tests verify real metric ranges, unavailable-sensor `None` handling, collector `start()`/`stop()` lifecycle, API responses, `15m`/`1h`/`24h` history filtering, and SQLite persistence.

---

## Limitations

- **Local machine only**: Monitors only the computer running ServerVista (no remote agent or SSH scraping).
- **Application response time vs. network latency**: Measures local Flask request handling (`GET /api/health`), not external internet latency.
- **History builds naturally**: On first launch, charts show an empty-state message until at least 2 real readings (10 seconds) are recorded.
- **24-hour retention**: Readings older than 24 hours are automatically pruned to keep the SQLite database lightweight.

---

## Troubleshooting

- **`ModuleNotFoundError: No module named 'psutil'`**: Activate `.venv` and run `pip install -r requirements.txt`.
- **Charts are blank**: Chart.js loads from jsDelivr CDN; ensure you have internet access or wait 10 seconds for at least 2 readings to be collected.
- **Database migration note**: Upgrading from the earlier simulated version adds a new `system_readings` table to `instance/servervista.db` without deleting any existing tables.
