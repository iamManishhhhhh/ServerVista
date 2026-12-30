const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const read = name => fs.readFileSync(path.join(__dirname, '..', 'static', name), 'utf8');

function element() {
  const handlers = {};
  const classes = new Set();
  return {
    textContent: '', disabled: false, attrs: {},
    classList: {toggle(name, force) { if (force) classes.add(name); else classes.delete(name); }, contains: n => classes.has(n)},
    setAttribute(k, v) { this.attrs[k] = v; },
    addEventListener(k, fn) { handlers[k] = fn; },
    fire(k) { if (handlers[k]) handlers[k](); }
  };
}

test('rain stops frames, remembers choice and respects reduced motion', () => {
  const button = element(), note = element(), canvas = element();
  canvas.getContext = () => ({fillRect() {}, fillText() {}});
  const elements = {'matrix-bg': canvas, rain: button, 'rain-note': note};
  let motionListener, scheduled = 0, cancelled = 0;
  const motion = {matches: false, addEventListener(_, fn) { motionListener = fn; }};
  const storage = new Map();
  let ready;
  vm.runInNewContext(read('matrix.js'), {
    document: {addEventListener(_, fn) { ready = fn; }, getElementById: id => elements[id]},
    window: {innerWidth: 800, innerHeight: 600, matchMedia: () => motion, addEventListener() {}},
    localStorage: {getItem: k => storage.get(k), setItem: (k,v) => storage.set(k,v)},
    requestAnimationFrame: () => ++scheduled, cancelAnimationFrame: () => cancelled++
  });
  ready();
  assert.equal(button.attrs['aria-pressed'], 'true');
  button.fire('click');
  assert.equal(button.attrs['aria-pressed'], 'false');
  assert.equal(storage.get('servervista_matrix_rain'), 'off');
  assert.equal(cancelled, 1);
  assert.equal(canvas.classList.contains('hidden'), true);
  button.fire('click');
  assert.equal(button.attrs['aria-pressed'], 'true');
  motion.matches = true; motionListener();
  assert.equal(button.disabled, true);
  assert.equal(button.attrs['aria-pressed'], 'false');
});

test('CSV contains UTC timestamp, units and blank unavailable values', () => {
  const els = {};
  const context = {
    document: {
      getElementById: id => els[id] ||= element(),
      querySelectorAll: () => []
    }
  };
  vm.runInNewContext(read('demo.js'), context);
  const csv = vm.runInNewContext("buildCsv([{timestamp:0,cpu_percent:0,memory_mb:12.5,uptime_seconds:null,sample_ms:1}])", context);
  assert.equal(csv, 'timestamp_utc,cpu_percent,memory_mib,uptime_seconds,sample_ms\n1970-01-01T00:00:00.000Z,0,12.5,,1');
});

test('chart updates CPU and memory using separate axes', () => {
  const els = {};
  let instance;
  function Chart(_, config) { instance = this; this.data = config.data; this.options = config.options; this.update = () => {}; }
  const context = {
    Chart,
    document: {
      getElementById: id => els[id] ||= element(),
      querySelectorAll: () => []
    }
  };
  vm.runInNewContext(read('demo.js'), context);
  vm.runInNewContext('rows = [{timestamp:0,cpu_percent:4,memory_mb:32}]; redraw();', context);
  assert.equal(instance.data.datasets[0].data[0], 4);
  assert.equal(instance.data.datasets[1].data[0], 32);
  assert.equal(instance.data.datasets[1].yAxisID, 'memory');
});
