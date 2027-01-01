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
  const browserWindow = {innerWidth: 800, innerHeight: 600, matchMedia: () => motion, addEventListener() {}};
  let ready;
  vm.runInNewContext(read('matrix.js'), {
    document: {addEventListener(_, fn) { ready = fn; }, getElementById: id => elements[id]},
    window: browserWindow,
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
  assert.equal(typeof browserWindow.setMatrixRainEnabled, 'function');
  browserWindow.setMatrixRainEnabled(false);
  assert.equal(storage.get('servervista_matrix_rain'), 'off');
  assert.equal(canvas.classList.contains('hidden'), true);
  browserWindow.setMatrixRainEnabled(true);
  assert.equal(storage.get('servervista_matrix_rain'), 'on');
  assert.equal(canvas.classList.contains('hidden'), false);
  motion.matches = true; motionListener();
  assert.equal(button.disabled, true);
  assert.equal(button.attrs['aria-pressed'], 'false');
});

test('dashboard matrix toggle initializes without the runtime demo rain button', () => {
  const canvas = element();
  canvas.getContext = () => ({fillRect() {}, fillText() {}});
  const storage = new Map();
  const motion = {matches: false, addEventListener() {}};
  let ready;
  const browserWindow = {innerWidth: 800, innerHeight: 600, matchMedia: () => motion, addEventListener() {}};
  vm.runInNewContext(read('matrix.js'), {
    document: {addEventListener(_, fn) { ready = fn; }, getElementById: id => id === 'matrix-bg' ? canvas : null},
    window: browserWindow,
    localStorage: {getItem: k => storage.get(k), setItem: (k,v) => storage.set(k,v)},
    requestAnimationFrame: () => 1,
    cancelAnimationFrame() {}
  });
  ready();
  assert.equal(typeof browserWindow.setMatrixRainEnabled, 'function');
  browserWindow.setMatrixRainEnabled(false);
  assert.equal(storage.get('servervista_matrix_rain'), 'off');
  assert.equal(canvas.classList.contains('hidden'), true);
  browserWindow.setMatrixRainEnabled(true);
  assert.equal(storage.get('servervista_matrix_rain'), 'on');
  assert.equal(canvas.classList.contains('hidden'), false);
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

test('account dashboard includes responsive alerts and estimated 24 hour uptime', () => {
  const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'devices.html'), 'utf8');
  const css = fs.readFileSync(path.join(__dirname, '..', 'static', 'dashboard.css'), 'utf8');
  const script = read('devices.js');
  assert.match(html, /aria-label="System alerts and uptime"/);
  assert.match(html, /id="alerts-list"/);
  assert.match(html, /id="uptime-value"/);
  assert.match(css, /\.ops-summary-grid\s*\{[^}]*grid-template-columns:\s*minmax\(0,1fr\) minmax\(260px,\.9fr\)/);
  assert.match(css, /@media\s*\(max-width:650px\)\s*\{\.ops-summary-grid\s*\{grid-template-columns:1fr/);
  assert.match(script, /Number\(reading\.cpu_percent\) >= 85/);
  assert.match(script, /Number\(reading\.ram_percent\) >= 90/);
  assert.match(script, /Number\(reading\.disk_percent\) >= 90/);
  assert.match(script, /estimated from 15s check-ins/);
  assert.match(script, /checkInAge > 45 \? 'Offline'/);
  assert.match(script, /liveBadge\.classList\.add\('paused'\)/);
  assert.match(css, /@media \(max-width: 680px\)/);
  assert.match(html, /account-dashboard-10/);
  assert.match(html, /accounts-19/);
});

test('device enrollment explains the token and terminal setup before and after connecting', () => {
  const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'devices.html'), 'utf8');
  const script = read('devices.js');
  assert.match(html, /Name this computer/);
  assert.match(html, /Connect and copy its token/);
  assert.match(html, /Run the agent in a terminal/);
  assert.match(html, /id="setup-mac-btn"/);
  assert.match(html, /id="setup-windows-btn"/);
  assert.match(html, /id="device-token" readonly/);
  assert.match(script, /Invoke-WebRequest -Uri/);
  assert.match(script, /curl -fsSL/);
  assert.match(script, /Paste the device token only into the agent prompt/);
});

test('account charts map CPU, RAM, disk, network and response time readings', () => {
  const els = {};
  const charts = [];
  function Chart(_, config) {
    this.data = config.data;
    this.options = config.options;
    this.update = () => {};
    charts.push(this);
  }
  const context = {
    Chart,
    document: {
      getElementById: id => els[id] ||= {
        classList: {add() {}, remove() {}},
        getContext: () => ({})
      }
    }
  };
  vm.runInNewContext(read('account-charts.js'), context);
  vm.runInNewContext('initCharts(); updateCharts([{timestamp:"2026-01-01T00:00:00Z",cpu_percent:12,ram_percent:34,disk_percent:56}],"15m");', context);
  assert.equal(charts.length, 4);
  assert.equal(charts[0].data.datasets[0].data[0].y, 12);
  assert.equal(charts[0].data.datasets[1].data[0].y, 34);
  assert.equal(charts[1].data.datasets[0].data[0].y, 56);
  vm.runInNewContext('updateCharts([{timestamp:"2026-01-01T00:00:00Z",network_download_mbps:7.5,network_upload_mbps:2.25,response_time_ms:31}],"15m");', context);
  assert.equal(charts[2].data.datasets[0].data[0].y, 7.5);
  assert.equal(charts[2].data.datasets[1].data[0].y, 2.25);
  assert.equal(charts[3].data.datasets[0].data[0].y, 31);
});

test('account dashboard includes aggregate network readings and privacy disclosure', () => {
  const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'devices.html'), 'utf8');
  const devices = read('devices.js');
  assert.match(html, /Network Download/);
  assert.match(html, /Network Activity/);
  assert.match(html, /Agent Response Time/);
  assert.match(html, /latency-chart/);
  assert.match(html, /aggregate network counters only/);
  assert.match(html, /network-chart/);
  assert.equal((devices.match(/--force-reinstall/g) || []).length, 2);
});

test('account dashboard uses one connected computer without a picker or device list', () => {
  const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'devices.html'), 'utf8');
  const devices = read('devices.js');
  assert.match(html, /Connect this computer/);
  assert.doesNotMatch(html, /device-picker/);
  assert.doesNotMatch(html, /Connected devices/);
  assert.ok(html.indexOf('id="device-connect-card"') < html.indexOf('class="overview-header"'));
  assert.match(devices, /device-connect-card'\)\.scrollIntoView/);
});

test('PKCE OAuth callback exchanges its code and reveals the account dashboard', async () => {
  const els = {};
  const local = new Map();
  const session = new Map([['servervista_account_session', 'stale-tab-copy'], ['servervista_oauth_pending', 'google']]);
  const calls = [];
  const freshSession = {access_token:'fresh-access', refresh_token:'fresh-refresh', expires_at:4102444800, user:{email:'person@example.com'}};
  let options;
  const context = {
    URLSearchParams,
    Date,
    Math,
    Promise,
    console,
    location: {origin:'https://servervista.example', pathname:'/', search:'?code=oauth-code', hash:''},
    history: {replaceState() {}},
    window: {
      localStorage: {getItem:k=>local.get(k) ?? null, setItem:(k,v)=>local.set(k,v), removeItem:k=>local.delete(k)},
      supabase: {createClient(_url, _key, opts) {
        options = opts;
        return {auth: {
          async setSession(tokens) { calls.push(['setSession', tokens]); return {data:{session:freshSession},error:null}; },
          async exchangeCodeForSession(code) { calls.push(['exchangeCodeForSession', code]); return {data:{session:freshSession},error:null}; },
          async getSession() { return {data:{session:null},error:null}; },
          async signOut() { return {error:null}; },
          async refreshSession() { return {data:{session:freshSession},error:null}; },
          onAuthStateChange() {}
        }};
      }}
    },
    localStorage: {getItem:k=>local.get(k) ?? null, setItem:(k,v)=>local.set(k,v), removeItem:k=>local.delete(k)},
    sessionStorage: {getItem:k=>session.get(k) ?? null, setItem:(k,v)=>session.set(k,v), removeItem:k=>session.delete(k)},
    fetch: async path => path === '/api/account/config'
      ? {ok:true, json:async()=>({configured:true,supabase_url:'https://auth.example',supabase_anon_key:'public'})}
      : {ok:false, status:503, json:async()=>({error:'storage unavailable'})},
    setInterval: () => 1,
    clearInterval() {},
    document: {
      getElementById: id => els[id] ||= {hidden:false,textContent:'',value:'',disabled:false,style:{},classList:{add(){},remove(){},toggle(){}},setAttribute(){},addEventListener(){}},
      querySelectorAll: () => []
    }
  };
  vm.runInNewContext(read('devices.js'), context);
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(options.auth.storage, context.window.localStorage);
  assert.equal(options.auth.autoRefreshToken, true);
  assert.equal(options.auth.flowType, 'pkce');
  assert.equal(calls[0][0], 'exchangeCodeForSession');
  assert.equal(calls[0][1], 'oauth-code');
  assert.equal(els['account-status'].textContent, 'Signed in');
  assert.equal(els['auth-panel'].hidden, true);
  assert.equal(els['account-panel'].hidden, false);
  assert.equal(session.has('servervista_account_session'), false);
  assert.equal(session.has('servervista_oauth_pending'), false);
});
