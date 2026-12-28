# ServerVista

**ServerVista** is a beginner-friendly, locally simulated server performance dashboard built with **Python**, **Flask**, **SQLite**, **HTML/CSS/JavaScript**, and **Chart.js**.

All servers (`web-prod-01`, `api-gateway-02`, `db-replica-01`) and performance metrics are fictional and generated locally.

---

## Features

- **4-Layer Architecture**: Browser dashboard → Flask REST API → Simulation engine → SQLite database
- **Live 5-Second Polling**: Metrics and charts update automatically every 5 seconds
- **No Duplicate Readings**: A single server-side simulation loop records readings so multiple open browser tabs share the same data
- **5 Simulation Scenarios**: `Normal`, `High CPU`, `Memory pressure`, `Slow responses`, and `Recovery`
- **Historical Trends**: `15m`, `1h`, and `24h` history views with automatic downsampling, CSV export, and 24-hour data retention
- **Host Management & Restart**: Add or delete fictional hosts from the UI, or simulate a restart (resets uptime to `0` while preserving disk storage)
- **Live Controls & Event Stream**: Pause/resume polling, manual refresh, and a terminal event log tracking threshold crossings and host actions
- **Matrix Terminal UI**: Pure-black `#000000` theme with Matrix green (`#00ff66`) highlights, monospace tabular numerals, and mobile support

---

## Prerequisites

- **Python 3.10+** (tested on Python 3.14)
- `pip` and `venv` (included with standard Python)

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

## Running ServerVista

Start the Flask development server:

```bash
python app.py
```

Then open your browser and visit:

```text
http://127.0.0.1:5001
```

*(ServerVista defaults to port `5001` to avoid conflicting with macOS AirPlay Receiver on port `5000`. You can override it with `PORT=8000 python app.py`.)*

The SQLite database (`instance/servervista.db`) is created and seeded automatically on first launch.

---

## Scenario Instructions

Use the **Scenario** dropdown in the dashboard (or `POST /api/servers/<id>/scenario`) to test how the dashboard reacts to different conditions:

- **Normal**: Healthy baseline (`10–45%` CPU, `30–65%` RAM, `30–150 ms` latency)
- **High CPU**: Heavy compute load (`75–96%` CPU, elevated latency)
- **Memory pressure**: High memory consumption (`80–97%` RAM)
- **Slow responses**: Network/database bottleneck (`350–900 ms` latency)
- **Recovery**: Smoothly trends all metrics back toward `Normal` ranges

Click **Simulate Restart** to reset uptime to `0s` and drop CPU/RAM/latency back to startup levels.

---

## REST API Examples

- **List all servers**:
  ```bash
  curl http://127.0.0.1:5001/api/servers
  ```

- **List available scenarios**:
  ```bash
  curl http://127.0.0.1:5001/api/scenarios
  ```

- **Get latest metrics for server `1`**:
  ```bash
  curl http://127.0.0.1:5001/api/servers/1/metrics
  ```

- **Get historical readings (`15m`, `1h`, or `24h`)**:
  ```bash
  curl "http://127.0.0.1:5001/api/servers/1/history?range=15m"
  ```

- **Change a server's scenario**:
  ```bash
  curl -X POST http://127.0.0.1:5001/api/servers/1/scenario \
    -H "Content-Type: application/json" \
    -d '{"scenario": "High CPU"}'
  ```

- **Simulate a server restart**:
  ```bash
  curl -X POST http://127.0.0.1:5001/api/servers/1/restart
  ```

- **Create a new fictional host**:
  ```bash
  curl -X POST http://127.0.0.1:5001/api/servers \
    -H "Content-Type: application/json" \
    -d '{"name": "cache-redis-01", "scenario": "Normal"}'
  ```

- **Delete a host**:
  ```bash
  curl -X DELETE http://127.0.0.1:5001/api/servers/4
  ```

- **Export history as CSV**:
  ```bash
  curl "http://127.0.0.1:5001/api/servers/1/export?range=15m" -o metrics.csv
  ```

---

## Running with Docker

```bash
docker build -t servervista .
docker run -p 5001:5001 servervista
```

---

## Running Automated Tests

Run the full `pytest` suite from the project root:

```bash
pytest -v
```

Tests cover metric bounds, gradual deltas, scenario convergence, uptime resets, API responses, `400`/`404` error handling, historical ordering, and SQLite persistence.

---

## Manual Desktop & Mobile Checklist

- [ ] **Desktop (`>= 1024px`)**: All 5 metric cards appear in one row; CPU/RAM and Response Time charts sit side by side.
- [ ] **Tablet (`~768px`)**: Metric cards wrap into 2 columns; charts stack cleanly.
- [ ] **Mobile (`<= 600px`)**: Header, controls, metric cards, and charts stack vertically without horizontal overflow.
- [ ] **Live Polling**: Wait 5–10 seconds and confirm the `Last updated` timestamp and charts advance automatically.
- [ ] **Multi-Tab Check**: Open two tabs to `http://127.0.0.1:5001` and confirm both show identical readings without duplicate timestamps.
- [ ] **Temporary Failure**: Stop `python app.py` briefly—verify the `Reconnecting...` status badge and warning banner appear, then recover automatically when restarted.

---

## Troubleshooting

- **`ModuleNotFoundError: No module named 'flask'`**: Make sure your `.venv` is activated (`source .venv/bin/activate`) before running `python app.py` or `pytest`.
- **Charts are blank**: Chart.js loads from jsDelivr CDN. Check your internet connection if the chart canvases remain empty.
- **Port 5000 already in use (macOS AirPlay Receiver)**: On macOS, AirPlay Receiver sometimes uses port `5000`. Either disable AirPlay Receiver in System Settings or run Flask on port `5001` (`flask --app app run --port 5001`).
- **Resetting the database**: Stop the server and delete `instance/servervista.db`. It will be recreated cleanly on the next run.
