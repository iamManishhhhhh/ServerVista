# ServerVista portfolio demo

## Project summary

ServerVista is a local system performance dashboard built with Flask, psutil, SQLite, JavaScript and Chart.js. It displays real CPU, memory, disk, uptime and local Flask response-time measurements. Users choose whether to enable monitoring and can pause collection, delete history and export readings as CSV.

The response-time measurement runs inside Flask and excludes network transit. ServerVista monitors the machine running the application.

## 45–60 second demo script

1. **0–10 seconds** — Introduce the problem. “I wanted a simple way to see how my computer is performing over time.”
2. **10–20 seconds** — Show the consent screen on a fresh installation or a fresh demo database. Explain the local storage and monitoring choice.
3. **20–35 seconds** — Allow monitoring and show the live metric cards. Let readings accumulate before recording so the charts have history.
4. **35–45 seconds** — Switch the history range and show the CSV export.
5. **45–60 seconds** — Open Privacy, demonstrate pause and resume, and show the Matrix Rain toggle. Explain that the readings come from the local machine.

## Recording preparation

Run the app locally using the setup instructions in the README. Allow monitoring and let it run for a few minutes before recording the chart segment. Use a separate fresh installation if you want to show first-run consent without changing your existing preferences or history. Check the visible hostname before sharing the recording.

## Resume description

Built a local system monitoring dashboard using Flask, psutil, SQLite and Chart.js, with live telemetry, historical charts, CSV export and user-controlled monitoring.

## Interview talking points

- Explain how the background collector stores readings and how the browser polls the API.
- Describe how consent and pause preferences persist across restarts.
- Explain why chart data is sampled while CSV exports retain individual readings.
- Discuss the single-process deployment model and why hosting changes which machine is monitored.
