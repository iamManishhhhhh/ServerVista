const el = id => document.getElementById(id);
let active = false, timer = null, rows = [], generation = 0, chart = null;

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

function redraw() {
  if (chart) {
    chart.data.labels = rows.map(r => new Date(r.timestamp).toLocaleTimeString());
    chart.data.datasets[0].data = rows.map(r => r.cpu_percent);
    chart.data.datasets[1].data = rows.map(r => r.memory_mb);
    chart.update();
  }
  el('chart-note').textContent = rows.length
    ? rows.length + ' session samples · CPU % and memory MiB' + (chart ? '' : ' · Chart unavailable')
    : 'Enable monitoring to begin.';
}

function buildCsv(samples) {
  const cell = v => v == null ? '' : String(v);
  return [
    'timestamp_utc,cpu_percent,memory_mib,uptime_seconds,sample_ms',
    ...samples.map(r => [new Date(r.timestamp).toISOString(), r.cpu_percent,
      r.memory_mb, r.uptime_seconds, r.sample_ms].map(cell).join(','))
  ].join('\n');
}

function stop() {
  active = false; generation++; clearTimeout(timer);
  el('toggle').textContent = 'Enable monitoring';
  el('status').textContent = 'Monitoring off';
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
    rows.push(r); if (rows.length > 180) rows.shift();
    const val = (v, unit) => v == null ? 'N/A' : v + unit;
    el('cpu').textContent = val(r.cpu_percent, '%');
    el('memory').textContent = val(r.memory_mb, ' MiB');
    el('uptime').textContent = val(r.uptime_seconds, ' s');
    el('duration').textContent = val(r.sample_ms, ' ms');
    el('status').textContent = 'Sampling · 15s';
    redraw();
  } catch (_) {
    if (active && g === generation) el('status').textContent = 'Request failed · retrying';
  }
  if (active && g === generation) timer = setTimeout(() => sample(g), 15000);
}

el('toggle').onclick = () => {
  if (active) { stop(); return; }
  active = true; generation++;
  el('toggle').textContent = 'Pause monitoring';
  sample(generation);
};
el('clear').onclick = () => { rows = []; redraw(); };
el('export').onclick = () => {
  if (!rows.length) { el('status').textContent = 'No samples to export'; return; }
  const url = URL.createObjectURL(new Blob([buildCsv(rows)], {type: 'text/csv'}));
  const a = document.createElement('a');
  a.href = url; a.download = 'servervista-session.csv'; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};
redraw();
