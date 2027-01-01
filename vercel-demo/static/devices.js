const byId = id => document.getElementById(id);
let service = null, accountSession = null, refreshTimer = null, oauthClient = null;
let refreshPromise = null, deviceLoadPromise = null;
let selectedDevice = null, selectedRange = '15m', chartsReady = false;
let authMode = 'signup';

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
  if (window.supabase?.createClient) {
    oauthClient = window.supabase.createClient(service.supabase_url, service.supabase_anon_key, {
      auth: {storage: window.localStorage, storageKey: 'servervista_oauth', persistSession: true,
        autoRefreshToken: true, detectSessionInUrl: false, flowType: 'pkce'}
    });
  }
  const recovery = new URLSearchParams(location.hash.replace(/^#/, ''));
  if (recovery.get('type') === 'recovery' && recovery.get('access_token')) {
    const recoveryAccessToken = recovery.get('access_token');
    const refreshToken = recovery.get('refresh_token');
    if (oauthClient && refreshToken) {
      const {error} = await oauthClient.auth.setSession({access_token: recoveryAccessToken, refresh_token: refreshToken});
      if (error) setMessage('recovery-message', error.message);
    }
    byId('auth-panel').hidden = true;
    byId('account-panel').hidden = true;
    byId('welcome-block').hidden = true;
    byId('recovery-panel').hidden = false;
    byId('account-status').textContent = 'Password reset';
    return;
  }
  if (oauthClient) {
    const callback = new URLSearchParams(location.search);
    const code = callback.get('code');
    const pendingOAuth = sessionStorage.getItem('servervista_oauth_pending');
    const accessToken = recovery.get('access_token');
    const refreshToken = recovery.get('refresh_token');
    if (code) {
      try {
        const {data, error} = await oauthClient.auth.exchangeCodeForSession(code);
        if (error) throw error;
        if (data.session) saveSession(data.session);
        sessionStorage.removeItem('servervista_oauth_pending');
        history.replaceState(null, '', location.pathname);
      } catch (error) {
        setMessage('auth-message', error.message || 'Google sign-in could not finish. Please try again.');
        sessionStorage.removeItem('servervista_oauth_pending');
        history.replaceState(null, '', location.pathname);
      }
    } else if (accessToken && refreshToken) {
      try {
        const {data, error} = await oauthClient.auth.setSession({access_token: accessToken, refresh_token: refreshToken});
        if (error) throw error;
        if (data.session) saveSession(data.session);
        sessionStorage.removeItem('servervista_oauth_pending');
        history.replaceState(null, '', location.pathname + location.search);
      } catch (error) {
        setMessage('auth-message', error.message || 'Social sign-in failed. Try again.');
        sessionStorage.removeItem('servervista_oauth_pending');
        history.replaceState(null, '', location.pathname + location.search);
      }
    } else if (callback.get('error_description') || callback.get('error') || recovery.get('error_description')) {
      setMessage('auth-message', callback.get('error_description') || callback.get('error') || recovery.get('error_description'));
      sessionStorage.removeItem('servervista_oauth_pending');
      history.replaceState(null, '', location.pathname + location.search);
    } else {
      try {
        const {data, error} = await oauthClient.auth.getSession();
        if (error) throw error;
        if (data.session) {
          saveSession(data.session);
          sessionStorage.removeItem('servervista_oauth_pending');
        } else {
          clearSession();
          if (pendingOAuth) setMessage('auth-message', 'Google returned without a session. Try again; if it repeats, send the message shown here.');
          sessionStorage.removeItem('servervista_oauth_pending');
        }
      } catch (error) {
        clearSession();
        setMessage('auth-message', error.message || 'Your sign-in expired. Please sign in again.');
        sessionStorage.removeItem('servervista_oauth_pending');
      }
    }
  }
  // Discard the old tab-only copy; SDK shared storage is the source of truth.
  localStorage.removeItem('servervista_account_session');
  sessionStorage.removeItem('servervista_account_session');
  sessionStorage.removeItem('servervista_oauth');
  if (accountSession?.refresh_token && (!accountSession.expires_at || accountSession.expires_at <= Math.floor(Date.now() / 1000) + 30)) {
    try { await refreshSession(); } catch (error) {
      clearSession();
      setMessage('auth-message', error.message || 'Your sign-in expired. Please sign in again.');
    }
  }
  showAccountState();
}

function saveSession(session) {
  accountSession = session;
}

function clearSession() {
  accountSession = null;
  localStorage.removeItem('servervista_account_session');
  sessionStorage.removeItem('servervista_account_session');
  sessionStorage.removeItem('servervista_oauth');
  localStorage.removeItem('servervista_oauth');
  if (oauthClient) oauthClient.auth.signOut({scope: 'local'}).catch(() => {});
  byId('agent-panel').hidden = true;
  byId('device-token').value = '';
}

async function refreshSession() {
  if (!refreshPromise) {
    refreshPromise = oauthClient.auth.refreshSession()
      .then(({data, error}) => {
        if (error) throw error;
        if (!data.session) throw Error('Sign in expired. Please sign in again.');
        saveSession(data.session);
        return data.session;
      })
      .finally(() => { refreshPromise = null; });
  }
  return refreshPromise;
}

async function api(path, options = {}, canRefresh = true) {
  const response = await fetch(path, {
    ...options,
    headers: {...(options.headers || {}), Authorization: 'Bearer ' + accountSession.access_token,
      ...(options.body ? {'Content-Type': 'application/json'} : {})},
    cache: 'no-store'
  });
  if (response.status === 401 && canRefresh && accountSession.refresh_token) {
    try { await refreshSession(); }
    catch (_) {
      clearSession();
      showAccountState();
      throw Error('Sign in expired. Please sign in again.');
    }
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
  byId('signout').hidden = !signedIn;
  byId('privacy-toggle-btn').hidden = !signedIn;
  byId('welcome-block').hidden = signedIn;
  if (signedIn) { byId('privacy-panel').hidden = false; byId('privacy-toggle-btn').setAttribute('aria-expanded', 'true'); }
  byId('account-status').textContent = signedIn ? 'Signed in' : 'Sign in required';
  if (signedIn) {
    if (!chartsReady && typeof initCharts === 'function') { initCharts(); chartsReady = true; }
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
  const {data, error} = await oauthClient.auth.signInWithPassword({email, password});
  if (error) throw error;
  saveSession(data.session);
  setMessage('auth-message', 'Signed in.');
  showAccountState();
}

function setAuthMode(mode) {
  authMode = mode;
  const signingUp = mode === 'signup';
  byId('signup-mode').classList.toggle('active', signingUp);
  byId('signin-mode').classList.toggle('active', !signingUp);
  byId('signup-mode').setAttribute('aria-selected', String(signingUp));
  byId('signin-mode').setAttribute('aria-selected', String(!signingUp));
  byId('auth-heading').textContent = signingUp ? 'Create your account' : 'Welcome back';
  byId('auth-subtitle').textContent = signingUp ? 'Start with your email. Your device data will be private to you.' : 'Sign in to see the devices connected to your account.';
  byId('auth-submit').innerHTML = signingUp ? 'Create account <span aria-hidden="true">→</span>' : 'Sign in <span aria-hidden="true">→</span>';
  byId('password').autocomplete = signingUp ? 'new-password' : 'current-password';
  setMessage('auth-message', '');
}

async function createAccount() {
  const {data, error} = await oauthClient.auth.signUp({
    email: byId('email').value.trim(), password: byId('password').value,
    options: {emailRedirectTo: location.origin + '/'}
  });
  if (error) throw error;
  if (data.session) {
    saveSession(data.session);
    setMessage('auth-message', 'Account created and signed in.');
    showAccountState();
  } else {
    setAuthMode('signin');
    setMessage('auth-message', 'Check your email to confirm your account, then sign in.');
  }
}

byId('auth-form').addEventListener('submit', async event => {
  event.preventDefault();
  const signingUp = authMode === 'signup';
  byId('auth-submit').disabled = true;
  setMessage('auth-message', signingUp ? 'Creating your account…' : 'Signing in…');
  try { if (signingUp) await createAccount(); else await signIn(); }
  catch (error) { setMessage('auth-message', error.message); }
  finally { byId('auth-submit').disabled = false; }
});

byId('signup-mode').addEventListener('click', () => setAuthMode('signup'));
byId('signin-mode').addEventListener('click', () => setAuthMode('signin'));
async function startSocialAuth(provider) {
  if (!service) { setMessage('auth-message', 'Account sign-in is still loading. Try again in a moment.'); return; }
  if (!oauthClient) { setMessage('auth-message', 'Social sign-in could not load. Refresh and try again.'); return; }
  const label = provider === 'google' ? 'Google' : 'GitHub';
  setMessage('auth-message', 'Opening ' + label + '…');
  sessionStorage.setItem('servervista_oauth_pending', provider);
  try {
    const {error} = await oauthClient.auth.signInWithOAuth({
      provider,
      options: {redirectTo: location.origin + '/'}
    });
    if (error) {
      sessionStorage.removeItem('servervista_oauth_pending');
      setMessage('auth-message', error.message || label + ' sign-in is unavailable.');
    }
  } catch (error) {
    sessionStorage.removeItem('servervista_oauth_pending');
    setMessage('auth-message', error.message || label + ' sign-in failed.');
  }
}
byId('auth-google').addEventListener('click', () => startSocialAuth('google'));
byId('auth-github').addEventListener('click', () => startSocialAuth('github'));

byId('recover-password').addEventListener('click', async () => {
  const email = byId('email').value.trim();
  if (!email) { setMessage('auth-message', 'Enter your email address first.'); return; }
  setMessage('auth-message', 'Sending password reset email…');
  try {
    const {error} = await oauthClient.auth.resetPasswordForEmail(email, {redirectTo: location.origin + '/'});
    if (error) throw error;
    setMessage('auth-message', 'If an account exists for that email, password reset instructions are on the way.');
  } catch (error) { setMessage('auth-message', error.message); }
});

byId('recovery-form').addEventListener('submit', async event => {
  event.preventDefault();
  setMessage('recovery-message', 'Updating password…');
  try {
    const {error} = await oauthClient.auth.updateUser({password: byId('new-password').value});
    if (error) throw error;
    history.replaceState(null, '', location.pathname + location.search);
    byId('recovery-panel').hidden = true;
    byId('auth-panel').hidden = false;
    byId('new-password').value = '';
    setMessage('auth-message', 'Password updated. Sign in with your new password.');
  } catch (error) { setMessage('recovery-message', error.message); }
});

function renderDevices(devices) {
  const activeDevices = devices.filter(device => !device.revoked);
  const previousId = selectedDevice?.id;
  selectedDevice = activeDevices.find(device => device.id === previousId) || activeDevices[0] || null;
  byId('device-connect-card').hidden = Boolean(selectedDevice);
  byId('privacy-status-badge').textContent = selectedDevice ? (!selectedDevice.monitoring_enabled ? 'Paused' : selectedDevice.last_seen ? 'Monitoring enabled' : 'Waiting for device') : 'No active device';
  for (const id of ['pause-monitoring-btn', 'allow-monitoring-btn', 'pause-delete-btn', 'revoke-device-btn', 'delete-history-btn']) byId(id).disabled = !selectedDevice;
  if (selectedDevice) {
    byId('pause-monitoring-btn').disabled = !selectedDevice.monitoring_enabled;
    byId('allow-monitoring-btn').disabled = selectedDevice.monitoring_enabled;
  }
  if (selectedDevice) loadDeviceDashboard(); else clearDashboard();
}

function clearDashboard() {
  byId('system-hostname').textContent = selectedDevice?.name || 'No device selected';
  byId('system-overview-subtitle').textContent = selectedDevice
    ? 'No readings yet from ' + selectedDevice.name + '. Start its ServerVista agent to see metrics.'
    : 'Connect this computer and run its ServerVista agent to see system metrics.';
  for (const id of ['metric-cpu', 'metric-ram', 'metric-disk', 'metric-network-download', 'metric-response', 'metric-uptime']) byId(id).textContent = '—';
  for (const id of ['tag-cpu', 'tag-ram']) { byId(id).textContent = 'Waiting'; byId(id).classList.add('neutral'); }
  byId('sub-ram').textContent = '— / —'; byId('sub-disk').textContent = '— / —';
  byId('sub-network').textContent = 'Upload — • received — • sent —';
  byId('tag-network').textContent = 'Waiting'; byId('tag-network').classList.add('neutral');
  byId('disk-progress-fill').style.width = '0%'; byId('disk-progress-track').setAttribute('aria-valuenow', '0');
  byId('status-banner').classList.add('hidden');
  renderOpsSummary(null, null);
  if (chartsReady) updateCharts([], selectedRange);
}

function formatDuration(seconds) {
  const total = Math.max(0, Math.round(Number(seconds) || 0));
  const hours = Math.floor(total / 3600), minutes = Math.floor(total % 3600 / 60);
  return hours ? hours + 'h ' + minutes + 'm' : (total > 0 && minutes === 0 ? '<1m' : minutes + 'm');
}

function renderOpsSummary(reading, availability) {
  const list = byId('alerts-list');
  const alerts = [];
  const liveBadge = byId('live-indicator');
  liveBadge.classList.remove('stale', 'offline', 'paused');
  if (!selectedDevice) byId('live-text').textContent = 'Waiting';
  else if (!selectedDevice.monitoring_enabled) {
    byId('live-text').textContent = 'Paused';
    liveBadge.classList.add('paused');
  } else if (!selectedDevice.last_seen) byId('live-text').textContent = 'Waiting';
  else {
    const lastSeenMs = Date.parse(selectedDevice.last_seen);
    const checkInAge = Number.isFinite(lastSeenMs) ? Math.max(0, (Date.now() - lastSeenMs) / 1000) : Infinity;
    byId('live-text').textContent = checkInAge > 45 ? 'Offline' : checkInAge > 30 ? 'Delayed' : 'Live • 15s';
    if (checkInAge > 45) liveBadge.classList.add('offline');
    else if (checkInAge > 30) liveBadge.classList.add('stale');
  }
  if (!selectedDevice) alerts.push({kind: 'neutral', text: 'Connect a computer to enable monitoring alerts.'});
  else if (!selectedDevice.monitoring_enabled) alerts.push({kind: 'neutral', text: 'Monitoring is paused.'});
  else if (!selectedDevice.last_seen) alerts.push({kind: 'neutral', text: 'Waiting for the agent’s first check-in.'});
  else {
    const lastSeenMs = Date.parse(selectedDevice.last_seen);
    const ageSeconds = Number.isFinite(lastSeenMs) ? Math.max(0, (Date.now() - lastSeenMs) / 1000) : Infinity;
    if (ageSeconds > 45) alerts.push({kind: 'crit', text: 'Agent offline · last check-in ' + formatDuration(ageSeconds) + ' ago.'});
    if (reading?.cpu_percent != null && Number(reading.cpu_percent) >= 85) alerts.push({kind: 'warn', text: 'CPU usage is high (' + Number(reading.cpu_percent).toFixed(1) + '%).'});
    if (reading?.ram_percent != null && Number(reading.ram_percent) >= 90) alerts.push({kind: 'warn', text: 'Memory usage is high (' + Number(reading.ram_percent).toFixed(1) + '%).'});
    if (reading?.disk_percent != null && Number(reading.disk_percent) >= 90) alerts.push({kind: 'warn', text: 'Disk usage is high (' + Number(reading.disk_percent).toFixed(1) + '%).'});
    if (!reading && ageSeconds <= 45) alerts.push({kind: 'neutral', text: 'Waiting for the agent’s first reading.'});
    if (alerts.length === 0) alerts.push({kind: 'healthy', text: 'No active alerts. Your computer is checking in normally.'});
  }
  list.replaceChildren();
  alerts.forEach(alert => {
    const item = document.createElement('li');
    item.className = 'alert-item ' + alert.kind;
    const dot = document.createElement('span');
    dot.className = 'alert-dot';
    dot.setAttribute('aria-hidden', 'true');
    const message = document.createElement('span');
    message.textContent = alert.text;
    item.append(dot, message);
    list.append(item);
  });
  const activeCount = alerts.filter(alert => alert.kind === 'warn' || alert.kind === 'crit').length;
  const statusLabel = alerts[0]?.kind === 'healthy' ? 'All clear' :
    !selectedDevice ? 'Set up' : !selectedDevice.monitoring_enabled ? 'Paused' : 'Waiting';
  byId('alert-count').textContent = activeCount ? activeCount + (activeCount === 1 ? ' alert' : ' alerts') : statusLabel;
  byId('alert-count').classList.toggle('neutral', activeCount === 0);
  byId('alert-count').classList.toggle('warn', activeCount > 0 && !alerts.some(alert => alert.kind === 'crit'));
  byId('alert-count').classList.toggle('crit', alerts.some(alert => alert.kind === 'crit'));

  const uptime = availability?.uptime_percent;
  const value = byId('uptime-value'), fill = byId('uptime-fill'), track = byId('uptime-track');
  if (!selectedDevice || uptime == null || !selectedDevice.last_seen) {
    value.textContent = '—'; fill.style.width = '0%'; track.setAttribute('aria-valuenow', '0');
    byId('uptime-detail').textContent = selectedDevice ? 'Waiting for check-in history.' : 'Connect a computer to start tracking uptime.';
    return;
  }
  const percent = Math.max(0, Math.min(100, Number(uptime)));
  value.textContent = percent.toFixed(2) + '%';
  fill.style.width = percent + '%';
  track.setAttribute('aria-valuenow', percent.toFixed(2));
  byId('uptime-detail').textContent = formatDuration(availability.online_seconds) + ' online of ' + formatDuration(availability.window_seconds) + ' tracked · estimated from 15s check-ins.';
}

function formatBytes(value) { return value == null ? '—' : (Number(value) / (1024 ** 3)).toFixed(1) + ' GB'; }
function formatNetworkBytes(value) {
  if (value == null) return '—';
  const bytes = Math.max(0, Number(value));
  if (bytes < 1000) return Math.round(bytes) + ' B';
  const units = ['kB', 'MB', 'GB', 'TB'];
  let amount = bytes / 1000, index = 0;
  while (amount >= 1000 && index < units.length - 1) { amount /= 1000; index++; }
  return amount.toFixed(1) + ' ' + units[index];
}
function formatNetworkRate(value) { return value == null ? '—' : Number(value).toFixed(2) + ' Mbps'; }
function formatUptime(value) {
  if (value == null) return '—';
  const seconds = Math.max(0, Number(value));
  const days = Math.floor(seconds / 86400), hours = Math.floor(seconds % 86400 / 3600), minutes = Math.floor(seconds % 3600 / 60);
  return (days ? days + 'd ' : '') + hours + 'h ' + minutes + 'm';
}
function setMetricTag(id, value, warning, critical) {
  const tag = byId(id); tag.classList.remove('warn', 'crit', 'neutral');
  if (value == null) { tag.textContent = 'Waiting'; tag.classList.add('neutral'); }
  else if (value >= critical) { tag.textContent = 'Critical'; tag.classList.add('crit'); }
  else if (value >= warning) { tag.textContent = 'Elevated'; tag.classList.add('warn'); }
  else tag.textContent = 'Healthy';
}
function renderDeviceMetrics(reading, data = {}) {
  if (!reading) { clearDashboard(); return; }
  const setPercent = (id, value) => byId(id).textContent = value == null ? '—' : Number(value).toFixed(1) + '%';
  setPercent('metric-cpu', reading.cpu_percent); setMetricTag('tag-cpu', reading.cpu_percent, 65, 85);
  setPercent('metric-ram', reading.ram_percent); setMetricTag('tag-ram', reading.ram_percent, 70, 90);
  byId('metric-network-download').textContent = formatNetworkRate(reading.network_download_mbps);
  byId('sub-network').textContent = 'Upload ' + formatNetworkRate(reading.network_upload_mbps) + ' • received ' + formatNetworkBytes(reading.network_bytes_received) + ' • sent ' + formatNetworkBytes(reading.network_bytes_sent);
  byId('tag-network').textContent = reading.network_download_mbps == null && reading.network_upload_mbps == null ? 'Waiting' : 'Live';
  byId('tag-network').classList.toggle('neutral', reading.network_download_mbps == null && reading.network_upload_mbps == null);
  setPercent('metric-disk', reading.disk_percent); byId('tag-disk').textContent = selectedDevice?.name || 'Disk';
  const disk = reading.disk_percent == null ? 0 : Math.min(100, Math.max(0, Number(reading.disk_percent)));
  byId('disk-progress-fill').style.width = disk + '%'; byId('disk-progress-track').setAttribute('aria-valuenow', String(Math.round(disk)));
  byId('sub-ram').textContent = formatBytes(reading.ram_available_bytes) + ' available / ' + formatBytes(reading.ram_total_bytes) + ' total';
  byId('sub-disk').textContent = formatBytes(reading.disk_used_bytes) + ' / ' + formatBytes(reading.disk_total_bytes);
  byId('metric-response').textContent = reading.response_time_ms == null ? '—' : Number(reading.response_time_ms).toFixed(2) + ' ms';
  byId('metric-uptime').textContent = formatUptime(reading.uptime_seconds);
  byId('system-hostname').textContent = selectedDevice?.name || 'Connected device';
  byId('system-overview-subtitle').textContent = (data.os_name || 'Connected system') + (data.hostname ? ' • ' + data.hostname : '') + ' • latest reading ' + new Date(reading.timestamp).toLocaleTimeString();
  byId('live-text').textContent = 'Live • 15s';
  byId('last-updated').textContent = 'Updated ' + new Date(reading.timestamp).toLocaleTimeString();
}

async function loadDeviceDashboard() {
  if (!selectedDevice) { clearDashboard(); return; }
  const requestedDeviceId = selectedDevice.id;
  const requestedRange = selectedRange;
  try {
    const data = await api('/api/account/devices/' + encodeURIComponent(requestedDeviceId) + '/history?range=' + requestedRange);
    if (selectedDevice?.id !== requestedDeviceId || selectedRange !== requestedRange) return;
    const latest = data.readings?.at(-1);
    renderDeviceMetrics(latest, data);
    renderOpsSummary(latest, data.availability);
    if (chartsReady) updateCharts(data.readings || [], requestedRange);
    byId('status-banner').textContent = latest ? '' : 'No readings yet. Start the ServerVista agent on this computer.';
    byId('status-banner').classList.toggle('hidden', Boolean(latest));
  } catch (error) { byId('status-banner').textContent = error.message; byId('status-banner').classList.remove('hidden'); }
}

async function exportHistory(device) {
  try {
    const response = await fetch('/api/account/devices/' + encodeURIComponent(device.id) + '/history/export?range=' + selectedRange, {
      headers: {Authorization: 'Bearer ' + accountSession.access_token}, cache: 'no-store'
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      if (response.status === 401 && accountSession.refresh_token) {
        try { await refreshSession(); return exportHistory(device); }
        catch (_) { clearSession(); showAccountState(); throw Error('Sign in expired. Please sign in again.'); }
      }
      throw Error(data.error || 'Could not download history.');
    }
    const blob = await response.blob();
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob); link.download = 'servervista-' + device.id + '-' + selectedRange + '.csv';
    link.click(); URL.revokeObjectURL(link.href);
  } catch (error) { setMessage('device-message', error.message); }
}

document.querySelectorAll('.range-btn').forEach(button => button.addEventListener('click', () => {
  selectedRange = button.dataset.range;
  document.querySelectorAll('.range-btn').forEach(item => { const active = item === button; item.classList.toggle('active', active); item.setAttribute('aria-pressed', String(active)); });
  loadDeviceDashboard();
}));
byId('export-btn').addEventListener('click', () => selectedDevice && exportHistory(selectedDevice));
byId('privacy-toggle-btn').addEventListener('click', () => {
  const panel = byId('privacy-panel'), opening = panel.hidden;
  panel.hidden = !opening; byId('privacy-toggle-btn').setAttribute('aria-expanded', String(opening));
});
async function setMonitoring(enabled) {
  if (!selectedDevice) return;
  try {
    await api('/api/account/devices/' + encodeURIComponent(selectedDevice.id) + '/monitoring', {
      method: 'PATCH', body: JSON.stringify({enabled})
    });
    setMessage('device-message', enabled ? 'Monitoring allowed. The running agent will resume sending readings.' : 'Monitoring paused. New readings will not be stored.');
    await loadDevices();
  } catch (error) { setMessage('device-message', error.message); }
}
byId('pause-monitoring-btn').addEventListener('click', () => setMonitoring(false));
byId('allow-monitoring-btn').addEventListener('click', () => setMonitoring(true));
byId('pause-delete-btn').addEventListener('click', async () => {
  if (!selectedDevice || !confirm('Pause monitoring and permanently delete this device history?')) return;
  try {
    await api('/api/account/devices/' + encodeURIComponent(selectedDevice.id) + '/monitoring', {method:'PATCH', body:JSON.stringify({enabled:false})});
    await api('/api/account/devices/' + encodeURIComponent(selectedDevice.id) + '/history', {method:'DELETE'});
    setMessage('device-message', 'Monitoring paused and saved history deleted.'); await loadDevices();
  } catch (error) { setMessage('device-message', error.message); }
});
byId('delete-history-btn').addEventListener('click', async () => {
  if (!selectedDevice || !confirm('Delete all saved history for this device? This cannot be undone.')) return;
  try { await api('/api/account/devices/' + encodeURIComponent(selectedDevice.id) + '/history', {method:'DELETE'}); setMessage('device-message', 'Device history deleted.'); loadDeviceDashboard(); }
  catch (error) { setMessage('device-message', error.message); }
});
byId('revoke-device-btn').addEventListener('click', async () => {
  if (!selectedDevice || !confirm('Stop monitoring this device? Its agent token will be revoked.')) return;
  try {
    await api('/api/account/devices/' + encodeURIComponent(selectedDevice.id), {method:'DELETE'});
    await loadDevices();
    if (!selectedDevice) byId('device-connect-card').scrollIntoView({behavior:'smooth', block:'start'});
  }
  catch (error) { setMessage('device-message', error.message); }
});
byId('toggle-matrix-btn').addEventListener('click', () => {
  const enabled = localStorage.getItem('servervista_matrix_rain') === 'off';
  if (window.setMatrixRainEnabled) window.setMatrixRainEnabled(enabled);
  byId('toggle-matrix-btn').textContent = enabled ? 'Disable Matrix Rain' : 'Enable Matrix Rain';
});
byId('toggle-matrix-btn').textContent = localStorage.getItem('servervista_matrix_rain') === 'off'
  ? 'Enable Matrix Rain' : 'Disable Matrix Rain';

async function loadDevices() {
  if (deviceLoadPromise) return deviceLoadPromise;
  deviceLoadPromise = (async () => {
  try {
    const data = await api('/api/account/devices');
    renderDevices(data.devices || []);
  } catch (error) {
    if (error.message.includes('Sign in expired')) { clearSession(); showAccountState(); }
    else setMessage('device-message', error.message);
  }
  })().finally(() => { deviceLoadPromise = null; });
  return deviceLoadPromise;
}

byId('device-form').addEventListener('submit', async event => {
  event.preventDefault();
  setMessage('device-connect-message', 'Connecting this computer…');
  try {
    const data = await api('/api/account/devices', {
      method: 'POST', body: JSON.stringify({name: byId('device-name').value.trim()})
    });
    byId('device-token').value = data.device_token;
    byId('agent-panel').hidden = false;
    showSetup('mac');
    setMessage('setup-message', 'Device connected. Copy its token and finish setup below; the token will not be shown again.');
    byId('device-name').value = '';
    await loadDevices();
    byId('agent-panel').scrollIntoView({behavior: 'smooth', block: 'start'});
  } catch (error) { setMessage('device-connect-message', error.message); }
});

function setupText(os) {
  const url = location.origin;
  if (os === 'windows') return `py -m venv .venv\nInvoke-WebRequest -Uri "${url}/downloads/servervista-agent.zip" -OutFile servervista-agent.zip\n.\\.venv\\Scripts\\python.exe -m pip install --force-reinstall .\\servervista-agent.zip\n.\\.venv\\Scripts\\servervista-agent.exe --server-url "${url}"\nPaste the device token when prompted (input is hidden).`;
  return `python3 -m venv .venv\ncurl -fsSL "${url}/downloads/servervista-agent.zip" -o servervista-agent.zip\n.venv/bin/python -m pip install --force-reinstall ./servervista-agent.zip\n.venv/bin/servervista-agent --server-url "${url}"\nPaste the device token when prompted (input is hidden).`;
}

let setupPlatform = 'mac';
function showSetup(os) {
  setupPlatform = os;
  byId('agent-setup').textContent = setupText(os);
  const isWindows = os === 'windows';
  byId('setup-mac-btn').classList.toggle('active', !isWindows);
  byId('setup-windows-btn').classList.toggle('active', isWindows);
  byId('setup-mac-btn').setAttribute('aria-pressed', String(!isWindows));
  byId('setup-windows-btn').setAttribute('aria-pressed', String(isWindows));
}
byId('setup-mac-btn').addEventListener('click', () => showSetup('mac'));
byId('setup-windows-btn').addEventListener('click', () => showSetup('windows'));
byId('copy-agent-setup').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(byId('agent-setup').textContent);
    setMessage('setup-message', (setupPlatform === 'windows' ? 'Windows' : 'macOS/Linux') + ' terminal command copied. Paste the device token only into the agent prompt.');
  } catch (_) { setMessage('setup-message', 'Clipboard access is unavailable. Select and copy the command shown above.'); }
});

byId('copy-device-token').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(byId('device-token').value);
    setMessage('setup-message', 'One-time token copied. Paste it only into the ServerVista agent prompt.');
  } catch (_) { setMessage('setup-message', 'Clipboard access is unavailable. Select and copy the token manually.'); }
});

byId('signout').addEventListener('click', async () => {
  try { await oauthClient.auth.signOut(); } catch (_) { /* Local session still clears. */ }
  clearSession();
  selectedDevice = null;
  showAccountState();
});

loadService().catch(error => {
  byId('account-status').textContent = 'Could not connect';
  setMessage('auth-message', error.message);
});
