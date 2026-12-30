# ServerVista hosted dashboard

Live site: <https://servervista.vercel.app/>

This Vercel version measures the Python function handling each request after a visitor enables monitoring. CPU, memory, uptime, sample duration and timestamps are written to a shared PostgreSQL database when `DATABASE_URL` is configured. The public dashboard can show saved history for 15 minutes, 1 hour or 24 hours and export the selected range as CSV. The API only returns readings from the selected window; old database rows are pruned during subsequent writes.

The local ServerVista application remains the full machine monitor. The hosted version measures its Vercel function, not the visitor's computer. Visitors who enable monitoring contribute readings to the shared public chart. Do not send confidential workload data to this demo.

## Connect persistent storage

For Git-connected Vercel deployments, set the project's Root Directory to `vercel-demo`. Keep the repository connected to its `main` branch so each pushed commit builds the hosted app from this folder.

The database is PostgreSQL. Neon is a suitable free-tier provider for this project. Its current free plan lists 1 GB storage, 100 compute hours per project each month and 5 GB monthly public network transfer. If quotas are exceeded, Neon may suspend compute until the quota resets or the plan changes. Check the [current Neon plan details](https://neon.com/docs/introduction/plans) before relying on the free tier.

1. Create a PostgreSQL project in Neon and copy its pooled connection string.
2. In the Vercel project settings for `servervista`, add an environment variable named `DATABASE_URL` and paste the connection string. Apply it to Production.
3. Redeploy ServerVista so the new environment variable is available to its Python functions.
4. Open the dashboard, enable monitoring, and confirm that readings appear under Saved history. A table and time index are created automatically on the first saved reading.

Keep the connection string private. Do not commit it to GitHub or put it in browser JavaScript. Without `DATABASE_URL`, the cards and session chart still work, while the UI reports that saved history is unavailable.

The write endpoint allows at most one saved sample every 10 seconds across the shared deployment. A browser requests a sample every 15 seconds while monitoring is enabled. This limits database growth from multiple viewers. The dashboard exposes a rolling 24-hour history window. Old rows are pruned during successful writes, so physical cleanup may wait until the next write after a quiet period.

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m flask --app app run --port 5001
```

Set `DATABASE_URL` in your shell to a PostgreSQL connection string to exercise saved history locally. Without it, snapshots are available for the active browser session only.

## Main endpoints

- `POST /api/snapshot` with `{"consent": true}` reads the current function process and saves a reading when the database is available.
- `GET /api/history?range=15m|1h|24h` returns up to 180 chart points.
- `GET /api/history/export?range=15m|1h|24h` downloads all saved readings in the selected window as CSV.

## Stack

Python, Flask, psutil, PostgreSQL, psycopg, JavaScript, Chart.js and Vercel Functions.
