# ServerVista hosted dashboard and device accounts

Live site: <https://servervista.vercel.app/>

This Vercel version measures the Python function handling each request after a visitor enables monitoring. CPU, memory, uptime, sample duration and timestamps are written to a shared PostgreSQL database when `DATABASE_URL` is configured. The public dashboard can show saved history for 15 minutes, 1 hour or 24 hours and export the selected range as CSV. The API only returns readings from the selected window; old database rows are pruned during subsequent writes.

The homepage is the account entry point: first-time visitors can create an account or sign in, then enroll their own computers and see only their own device history in the System Overview dashboard. The dashboard includes privacy controls, current CPU/RAM/disk/network/uptime cards, range-filtered charts, and CSV export. The shared Vercel function demo is available at `/runtime`. A consent-based agent for macOS, Windows, and Linux sends aggregate CPU, RAM, disk, network throughput and byte totals, uptime, OS name, and hostname readings to the account API. Network data contains aggregate interface counters only; it does not inspect packets, destinations, apps, or browsing activity. It does not read files, process names, browser data, or passwords. The API exposes device readings for up to 24 hours.

The agent asks the person at the computer to type `YES` before sending metrics. It runs in the foreground and stops with Ctrl+C. Each enrolled device gets a random token shown once; only its SHA-256 hash is stored. Users can revoke a token from the dashboard. The package is served from `/downloads/servervista-agent.zip` so people do not need access to this private GitHub repository. The API only returns readings from the last 24 hours; physical cleanup runs on later writes from that device, so an inactive device's older rows can remain in Neon until it sends again.

This code is the product implementation. It is **not live for accounts until the Supabase and Neon environment settings below are added to Vercel and the deployment is refreshed**. This repository and its Vercel project are not changed by setting up these external services.

## Configure private device accounts

1. Create or select a Supabase project. Enable email/password sign-in and set its Site URL to `https://servervista.vercel.app`. Add `https://servervista.vercel.app/` to the allowed redirect URLs for email confirmation and password recovery. If email confirmation is enabled, keep it enabled and use Supabase's confirmation email flow.
2. Copy the project's API URL and public anon/publishable key. Add these Vercel Production environment variables:
   - `SUPABASE_URL` — the project API URL.
   - `SUPABASE_ANON_KEY` — the public anon or publishable key. This value is intentionally returned to the sign-in page; it is not a service-role secret.
   - `DATABASE_URL` — the existing Neon pooled PostgreSQL connection string.
3. For Supabase projects that still sign access tokens with the legacy HS256 secret, set `SUPABASE_JWT_SECRET` in Vercel. For projects using asymmetric signing keys, leave this unset; the API verifies signatures with Supabase's published JWKS. Never put the service-role key or JWT secret in browser code or Git.
4. Redeploy the Vercel project. Open the homepage, create an account, confirm the email if requested, and sign in. The API creates device tables and indexes in Neon on first use.
5. Add a device, copy the one-time token, then copy the macOS/Linux or Windows setup block. The setup downloads the agent package from this app and installs it in a Python virtual environment. Paste the token at the hidden prompt and type `YES` to start sending metrics.

### Enable Google and GitHub sign-in

The buttons use Supabase OAuth. In **Supabase → Authentication → Sign In / Providers**, enable Google and GitHub and add each provider's client ID and secret. Create a Google OAuth web client with `https://servervista.vercel.app` as an authorized JavaScript origin. For each provider, set its authorized redirect/callback URI to `https://tgwqtyirocmtirivgkpc.supabase.co/auth/v1/callback`. For GitHub, use `https://servervista.vercel.app` as the OAuth app homepage. Keep `https://servervista.vercel.app/` in Supabase's application redirect allowlist. No provider secret belongs in Vercel or this repository; Supabase stores those credentials.

The hosted database credentials stay on Vercel. Account APIs validate Supabase JWTs server-side and filter device reads, exports, history deletion, and revocation by the authenticated owner. Each account can have up to 10 active devices. The dashboard can show recent CPU/RAM/disk percentages, request a password reset, delete device history, revoke a device, and download 24-hour CSV history. Revoking a device stops future uploads but retains existing readings until normal 24-hour pruning.

This first release does not include self-service account deletion or a background service installer. Users can remove individual devices and their readings; account removal still needs an operator workflow.

The agent requires Python 3.10 or newer. It sends one snapshot every 15 seconds, requires HTTPS outside localhost, and retries temporary network failures with backoff. The user can stop it with Ctrl+C. A future installer/service package would be needed for background start-on-boot behavior.

## Connect persistent storage

For Git-connected Vercel deployments, set the project's Root Directory to `vercel-demo`. Keep the repository connected to its `main` branch so each pushed commit builds the hosted app from this folder.

The database is PostgreSQL. Neon is a suitable free-tier provider for this project. Its current free plan lists 1 GB storage, 100 compute hours per project each month and 5 GB monthly public network transfer. If quotas are exceeded, Neon may suspend compute until the quota resets or the plan changes. Check the [current Neon plan details](https://neon.com/docs/introduction/plans) before relying on the free tier.

1. Reuse the existing Neon project if `DATABASE_URL` is already available. Otherwise, create a PostgreSQL project in Neon and copy its pooled connection string.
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
- `GET /` serves account sign-in and device management; `GET /devices` remains an alias.
- `GET /runtime` serves the shared Vercel function demo.
- `POST /api/agent/snapshot` accepts a device-token-authenticated snapshot.
- `GET /api/account/devices` lists only the signed-in account's devices.
- `POST /api/account/devices` enrolls a device and returns its token once.
- `GET /api/account/devices/<id>/history?range=15m|1h|24h` returns that owner's history.
- `GET /downloads/servervista-agent.zip` downloads the Python agent source package.

## Stack

Python, Flask, psutil, PostgreSQL, psycopg, JavaScript, Chart.js and Vercel Functions.
