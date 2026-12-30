const byId = id => document.getElementById(id);
let service = null, accountSession = null, refreshTimer = null, recoveryAccessToken = null;
const sessionKey = 'servervista_account_session';

function setMessage(id, text) { byId(id).textContent = text || ''; }

async function loadService() {
  const response = await fetch('/api/account/config', {cache: 'no-store'});
  const config = await response.json();
  if (!response.ok || !config.configured) {
    byId('setup-message').hidden = false;
    byId('account-status').textContent = 'Setup required';
    return;
  }
  service = config;
  const recovery = new URLSearchParams(location.hash.replace(/^#/, ''));
  if (recovery.get('type') === 'recovery' && recovery.get('access_token')) {
    recoveryAccessToken = recovery.get('access_token');
    byId('auth-panel').hidden = true;
    byId('account-panel').hidden = true;
    byId('recovery-panel').hidden = false;
    byId('account-status').textContent = 'Password reset';
    return;
  }
  const saved = sessionStorage.getItem(sessionKey);
  if (saved) {
    try { accountSession = JSON.parse(saved); } catch (_) { sessionStorage.removeItem(sessionKey); }
  }
  if (accountSession?.refresh_token) {
    try { await refreshSession(); } catch (_) { clearSession(); }
  }
  showAccountState();
}

function saveSession(session) {
  accountSession = session;
  sessionStorage.setItem(sessionKey, JSON.stringify(session));
}

function clearSession() {
  accountSession = null;
  sessionStorage.removeItem(sessionKey);
  byId('agent-panel').hidden = true;
  byId('device-token').value = '';
}

async function authRequest(path, payload) {
  const response = await fetch(service.supabase_url + '/auth/v1' + path, {
    method: 'POST',
    headers: {'Content-Type': 'application/json', apikey: service.supabase_anon_key},
    body: JSON.stringify(payload)
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Error(data.msg || data.message || data.error_description || data.error || 'Sign-in request failed.');
  return data;
}

async function refreshSession() {
  const refreshed = await authRequest('/token?grant_type=refresh_token', {refresh_token: accountSession.refresh_token});
  saveSession(refreshed);
}

async function api(path, options = {}, canRefresh = true) {
  const response = await fetch(path, {
    ...options,
    headers: {...(options.headers || {}), Authorization: 'Bearer ' + accountSession.access_token,
      ...(options.body ? {'Content-Type': 'application/json'} : {})},
    cache: 'no-store'
  });
  if (response.status === 401 && canRefresh && accountSession.refresh_token) {
    await refreshSession();
    return api(path, options, false);
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Error(data.error || 'Request failed.');
  return data;
}

function showAccountState() {
  const signedIn = Boolean(accountSession?.access_token);
  byId('auth-panel').hidden = signedIn;
  byId('account-panel').hidden = !signedIn;
  byId('account-status').textContent = signedIn ? 'Signed in' : 'Sign in required';
  if (signedIn) {
    byId('signed-in-as').textContent = accountSession.user?.email || 'Signed in';
    loadDevices();
    clearInterval(refreshTimer);
    refreshTimer = setInterval(loadDevices, 15000);
  } else {
    clearInterval(refreshTimer);
  }
}

async function signIn() {
  const email = byId('email').value.trim();
  const password = byId('password').value;
  const data = await authRequest('/token?grant_type=password', {email, password});
  saveSession(data);
  setMessage('auth-message', 'Signed in.');
  showAccountState();
}

byId('auth-form').addEventListener('submit', async event => {
  event.preventDefault();
  setMessage('auth-message', 'Signing in…');
  try { await signIn(); } catch (error) { setMessage('auth-message', error.message); }
});

byId('signup').addEventListener('click', async () => {
  setMessage('auth-message', 'Creating account…');
  try {
    const data = await authRequest('/signup', {
      email: byId('email').value.trim(), password: byId('password').value
    });
    if (data.access_token) {
      saveSession(data);
      setMessage('auth-message', 'Account created and signed in.');
      showAccountState();
    } else {
      setMessage('auth-message', 'Check your email to confirm the account, then sign in.');
    }
  } catch (error) { setMessage('auth-message', error.message); }
});

byId('recover-password').addEventListener('click', async () => {
  const email = byId('email').value.trim();
  if (!email) { setMessage('auth-message', 'Enter your email address first.'); return; }
  setMessage('auth-message', 'Sending password reset email…');
  try {
    await authRequest('/recover', {email, redirect_to: location.origin + '/devices'});
    setMessage('auth-message', 'If an account exists for that email, password reset instructions are on the way.');
  } catch (error) { setMessage('auth-message', error.message); }
});

byId('recovery-form').addEventListener('submit', async event => {
  event.preventDefault();
  setMessage('recovery-message', 'Updating password…');
  try {
    const response = await fetch(service.supabase_url + '/auth/v1/user', {method: 'PUT', headers: {
      'Content-Type': 'application/json', apikey: service.supabase_anon_key,
      Authorization: 'Bearer ' + recoveryAccessToken
    }, body: JSON.stringify({password: byId('new-password').value})});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw Error(data.msg || data.message || data.error_description || 'Could not update password.');
    recoveryAccessToken = null;
    history.replaceState(null, '', location.pathname + location.search);
    byId('recovery-panel').hidden = true;
    byId('auth-panel').hidden = false;
    byId('new-password').value = '';
    setMessage('auth-message', 'Password updated. Sign in with your new password.');
  } catch (error) { setMessage('recovery-message', error.message); }
});

function renderDevices(devices) {
  const list = byId('devices-list');
  list.replaceChildren();
  if (!devices.length) {
    const empty = document.createElement('p');
    empty.className = 'sub'; empty.textContent = 'No devices yet. Add one above, then install the agent.';
    list.append(empty); return;
  }
  for (const device of devices) {
    const card = document.createElement('article');
    const title = document.createElement('h3'); title.textContent = device.name;
    const status = document.createElement('p'); status.className = 'sub';
    status.textContent = device.revoked ? 'Revoked' : device.last_seen ? 'Last seen ' + new Date(device.last_seen).toLocaleString() : 'Waiting for first reading';
    card.append(title, status);
    if (!device.revoked) {
      const actions = document.createElement('div'); actions.className = 'actions';
      const historyButton = document.createElement('button'); historyButton.type = 'button'; historyButton.textContent = 'View latest metrics';
      historyButton.addEventListener('click', () => showLatest(device, card));
      actions.append(historyButton);
      const exportButton = document.createElement('button'); exportButton.type = 'button'; exportButton.textContent = 'Download 24h CSV';
      exportButton.addEventListener('click', () => exportHistory(device));
      actions.append(exportButton);
      const deleteHistory = document.createElement('button'); deleteHistory.type = 'button'; deleteHistory.textContent = 'Delete history';
      deleteHistory.addEventListener('click', async () => {
        if (!confirm('Delete all saved readings for this device? This cannot be undone.')) return;
        try {
          await api('/api/account/devices/' + encodeURIComponent(device.id) + '/history', {method: 'DELETE'});
          setMessage('device-message', 'Device history deleted.');
          const metrics = card.querySelector('.device-metrics');
          if (metrics) metrics.textContent = '';
        } catch (error) { setMessage('device-message', error.message); }
      });
      actions.append(deleteHistory);
      const revoke = document.createElement('button'); revoke.type = 'button'; revoke.textContent = 'Revoke device';
      revoke.addEventListener('click', async () => {
        if (!confirm('Revoke this device token? It will stop sending readings.')) return;
        try { await api('/api/account/devices/' + encodeURIComponent(device.id), {method: 'DELETE'}); await loadDevices(); }
        catch (error) { setMessage('device-message', error.message); }
      });
      actions.append(revoke);
      const metrics = document.createElement('div'); metrics.className = 'device-metrics'; metrics.setAttribute('aria-live', 'polite');
      card.append(actions, metrics);
    }
    list.append(card);
  }
}

async function showLatest(device, card) {
  const panel = card.querySelector('.device-metrics');
  panel.textContent = 'Loading readings…';
  try {
    const data = await api('/api/account/devices/' + encodeURIComponent(device.id) + '/history?range=15m');
    const reading = data.readings?.at(-1);
    if (!reading) { panel.textContent = 'No readings yet. Start the agent on this computer.'; return; }
    panel.replaceChildren();
    const values = [
      ['CPU', reading.cpu_percent, '%'], ['RAM', reading.ram_percent, '%'],
      ['Disk', reading.disk_percent, '%'],
    ];
    for (const [name, value, unit] of values) {
      const line = document.createElement('p');
      line.textContent = `${name}: ${value == null ? '—' : Number(value).toFixed(1) + unit}`;
      panel.append(line);
    }
    const updated = document.createElement('small');
    updated.textContent = 'Reading at ' + new Date(reading.timestamp).toLocaleString();
    panel.append(updated);
  } catch (error) { panel.textContent = error.message; }
}

async function exportHistory(device) {
  try {
    const response = await fetch('/api/account/devices/' + encodeURIComponent(device.id) + '/history/export?range=24h', {
      headers: {Authorization: 'Bearer ' + accountSession.access_token}, cache: 'no-store'
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      if (response.status === 401 && accountSession.refresh_token) { await refreshSession(); return exportHistory(device); }
      throw Error(data.error || 'Could not download history.');
    }
    const blob = await response.blob();
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob); link.download = 'servervista-' + device.id + '-24h.csv';
    link.click(); URL.revokeObjectURL(link.href);
  } catch (error) { setMessage('device-message', error.message); }
}

async function loadDevices() {
  try {
    const data = await api('/api/account/devices');
    renderDevices(data.devices || []);
    setMessage('device-message', 'Device list updated.');
  } catch (error) {
    if (error.message.includes('Sign in')) { clearSession(); showAccountState(); }
    else setMessage('device-message', error.message);
  }
}

byId('device-form').addEventListener('submit', async event => {
  event.preventDefault();
  setMessage('device-message', 'Enrolling device…');
  try {
    const data = await api('/api/account/devices', {
      method: 'POST', body: JSON.stringify({name: byId('device-name').value.trim()})
    });
    byId('device-token').value = data.device_token;
    byId('agent-panel').hidden = false;
    showSetup('mac');
    setMessage('device-message', 'Device enrolled. Copy the token now; it will not be shown again.');
    byId('device-name').value = '';
    await loadDevices();
    byId('agent-panel').scrollIntoView({behavior: 'smooth', block: 'start'});
  } catch (error) { setMessage('device-message', error.message); }
});

function setupText(os) {
  const url = location.origin;
  if (os === 'windows') return `py -m venv .venv\nInvoke-WebRequest -Uri "${url}/downloads/servervista-agent.zip" -OutFile servervista-agent.zip\n.\\.venv\\Scripts\\python.exe -m pip install .\\servervista-agent.zip\n.\\.venv\\Scripts\\servervista-agent.exe --server-url "${url}"\nPaste the device token when prompted (input is hidden).`;
  return `python3 -m venv .venv\ncurl -fsSL "${url}/downloads/servervista-agent.zip" -o servervista-agent.zip\n.venv/bin/python -m pip install ./servervista-agent.zip\n.venv/bin/servervista-agent --server-url "${url}"\nPaste the device token when prompted (input is hidden).`;
}

function showSetup(os) { byId('agent-setup').textContent = setupText(os); }
byId('copy-agent-setup').addEventListener('click', async () => {
  showSetup('mac'); await navigator.clipboard.writeText(byId('agent-setup').textContent);
  setMessage('device-message', 'macOS/Linux setup copied. Keep the token private.');
});
byId('copy-windows-setup').addEventListener('click', async () => {
  showSetup('windows'); await navigator.clipboard.writeText(byId('agent-setup').textContent);
  setMessage('device-message', 'Windows setup copied. Keep the token private.');
});

byId('copy-device-token').addEventListener('click', async () => {
  await navigator.clipboard.writeText(byId('device-token').value);
  setMessage('device-message', 'One-time token copied. Paste it only into the ServerVista agent prompt.');
});

byId('signout').addEventListener('click', async () => {
  try {
    await fetch(service.supabase_url + '/auth/v1/logout', {method: 'POST', headers: {
      apikey: service.supabase_anon_key,
      Authorization: 'Bearer ' + accountSession.access_token
    }});
  } catch (_) { /* Local session still clears. */ }
  clearSession();
  byId('devices-list').replaceChildren();
  showAccountState();
});

loadService().catch(error => {
  byId('account-status').textContent = 'Could not connect';
  setMessage('auth-message', error.message);
});
