const el = id => document.getElementById(id);
const historyRanges = { '15m': 15 * 60_000, '1h': 60 * 60_000, '24h': 24 * 60 * 60_000 };
let active = false, timer = null, sessionRows = [], rows = [], generation = 0;
let selectedRange = '15m', storageConfigured = null, historyMessage = '', chart = null;

if (typeof Chart !== 'undefined') {
  chart = new Chart(el('chart'), {
    type: 'line',
    data: {labels: [], datasets: [
      {label: 'CPU %', data: [], borderColor: '#31f56c', pointRadius: 2, pointHitRadius: 8, yAxisID: 'cpu'},
      {label: 'Memory MiB', data: [], borderColor: '#a995ff', pointRadius: 2, pointHitRadius: 8, yAxisID: 'memory'}
    ]},
    options: {
      responsive: true, maintainAspectRatio: false, animation: false,
      scales: {
        x: {ticks: {color: '#9ab6a0', maxTicksLimit: 6}},
        cpu: {type: 'linear', position: 'left', beginAtZero: true, title: {display: true, text: 'CPU %', color: '#31f56c'}, ticks: {color: '#9ab6a0'}},
        memory: {type: 'linear', position: 'right', beginAtZero: true, title: {display: true, text: 'Memory MiB', color: '#a995ff'}, grid: {drawOnChartArea: false}, ticks: {color: '#9ab6a0'}}
      }
    }
  });
}

function sessionRowsForRange() {
  const start = Date.now() - historyRanges[selectedRange];
  return sessionRows.filter(r => r.timestamp >= start);
}

function redraw() {
  if (chart) {
    chart.data.labels = rows.map(r => new Date(r.timestamp).toLocaleTimeString());
    chart.data.datasets[0].data = rows.map(r => r.cpu_percent);
    chart.data.datasets[1].data = rows.map(r => r.memory_mb);
    chart.update();
  }
  if (historyMessage) {
    el('chart-note').textContent = historyMessage;
  } else if (storageConfigured === false) {
    el('chart-note').textContent = 'Database not connected. Showing this browser session only. Connect DATABASE_URL to save history across visits.';
  } else if (rows.length) {
    el('chart-note').textContent = rows.length + ' chart points · ' + selectedRange + ' saved history · CPU % and memory MiB';
  } else {
    el('chart-note').textContent = 'No saved readings in this range yet. Enable monitoring to add some.';
  }
}

function buildCsv(samples) {
  const cell = value => value == null ? '' : String(value);
  return [
    'timestamp_utc,cpu_percent,memory_mib,uptime_seconds,sample_ms',
    ...samples.map(r => [new Date(r.timestamp).toISOString(), r.cpu_percent,
      r.memory_mb, r.uptime_seconds, r.sample_ms].map(cell).join(','))
  ].join('\n');
}

async function refreshHistory() {
  try {
    const response = await fetch('/api/history?range=' + encodeURIComponent(selectedRange), {cache: 'no-store'});
    const payload = await response.json();
    if (!response.ok) {
      if (payload.storage_configured === true) {
        storageConfigured = true;
        historyMessage = 'Saved history storage is temporarily unavailable. Showing samples from this browser session.';
        rows = sessionRowsForRange();
        redraw();
        return;
      }
      throw Error(payload.error || 'History unavailable');
    }
    historyMessage = '';
    storageConfigured = payload.storage_configured === true;
    rows = payload.readings || [];
  } catch (_) {
    historyMessage = '';
    storageConfigured = false;
    rows = sessionRowsForRange();
  }
  redraw();
}

function stop() {
  active = false; generation++; clearTimeout(timer);
  el('toggle').textContent = 'Enable monitoring';
  if (storageConfigured !== false) el('status').textContent = 'Monitoring off';
}

async function sample(g) {
  if (!active || g !== generation) return;
  try {
    const response = await fetch('/api/snapshot', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({consent: true})
    });
    if (!response.ok) throw Error('Snapshot unavailable');
    const r = await response.json();
    if (!active || g !== generation) return;
    sessionRows.push(r);
    if (sessionRows.length > 5760) sessionRows.shift();
    const val = (v, unit) => v == null ? 'N/A' : v + unit;
    el('cpu').textContent = val(r.cpu_percent, '%');
    el('memory').textContent = val(r.memory_mb, ' MiB');
    el('uptime').textContent = val(r.uptime_seconds, ' s');
    el('duration').textContent = val(r.sample_ms, ' ms');
    storageConfigured = r.storage_configured === true;
    el('status').textContent = r.storage_warning ? 'Saving unavailable · session only' :
      storageConfigured ? 'Sampling · saved for 24h' : 'Sampling · session only';
    await refreshHistory();
  } catch (_) {
    if (active && g === generation) el('status').textContent = 'Request failed · retrying';
  }
  if (active && g === generation) timer = setTimeout(() => sample(g), 15000);
}

el('toggle').onclick = () => {
  if (active) { stop(); return; }
  active = true; generation++;
  el('toggle').textContent = 'Pause monitoring';
  el('status').textContent = 'Starting monitoring';
  sample(generation);
};

document.querySelectorAll('.range-btn').forEach(button => {
  button.addEventListener('click', () => {
    selectedRange = button.dataset.range;
    document.querySelectorAll('.range-btn').forEach(item => {
      const selected = item === button;
      item.classList.toggle('active', selected);
      item.setAttribute('aria-pressed', String(selected));
    });
    refreshHistory();
  });
});

el('export').onclick = () => {
  if (storageConfigured === true) {
    window.location.href = '/api/history/export?range=' + encodeURIComponent(selectedRange);
    return;
  }
  const samples = sessionRowsForRange();
  if (!samples.length) { el('status').textContent = 'No samples to export in this range'; return; }
  const url = URL.createObjectURL(new Blob([buildCsv(samples)], {type: 'text/csv'}));
  const a = document.createElement('a');
  a.href = url; a.download = 'servervista-' + selectedRange + '-session.csv'; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};

refreshHistory();
