"""ServerVista's on-demand, session-only Vercel portfolio demo."""
import os
import time

import psutil
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)


@app.get("/")
def index():
    return render_template("index.html")


@app.post("/api/snapshot")
def snapshot():
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or body.get("consent") is not True:
        return jsonify(error="Enable monitoring to request a snapshot."), 400
    start = time.perf_counter()
    process = psutil.Process(os.getpid())
    values = {"timestamp": int(time.time() * 1000)}
    try:
        values["cpu_percent"] = process.cpu_percent(interval=0.1)
    except (psutil.Error, OSError):
        values["cpu_percent"] = None
    try:
        values["memory_mb"] = round(process.memory_info().rss / (1024 ** 2), 2)
    except (psutil.Error, OSError):
        values["memory_mb"] = None
    try:
        values["uptime_seconds"] = max(0, int(time.time() - process.create_time()))
    except (psutil.Error, OSError):
        values["uptime_seconds"] = None
    values["sample_ms"] = round((time.perf_counter() - start) * 1000, 2)
    response = jsonify(values)
    response.headers["Cache-Control"] = "no-store"
    return response
