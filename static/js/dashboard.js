/**
 * Dashboard controller for ServerVista.
 *
 * Polls the Flask REST API every 5 seconds, updates telemetry tiles and charts,
 * manages host CRUD, CSV export, pause/resume, and logs threshold/control events.
 */

const POLL_INTERVAL_MS = 5000;
const MAX_LOG_ENTRIES = 50;

const state = {
    serverId: null,
    range: "15m",
    pollTimer: null,
    paused: false,
    scenarioDescriptions: {},
    lastLevels: {
        cpu: null,
        ram: null,
        response: null,
    },
};

function formatUptime(totalSeconds) {
    const seconds = Math.max(0, Number(totalSeconds) || 0);
    const days = Math.floor(seconds / 86400);
    const hours = Math.floor((seconds % 86400) / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const secs = seconds % 60;

    if (days > 0) {
        return `${days}d ${hours}h ${minutes}m ${secs}s`;
    }
    return `${hours}h ${minutes}m ${secs}s`;
}

function logEvent(level, message) {
    const logList = document.getElementById("event-log");
    if (!logList) {
        return;
    }

    const timeStr = new Date().toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false,
    });

    const item = document.createElement("li");
    item.innerHTML = `<span class="event-time">[${timeStr}]</span><span class="event-level ${level}">[${level.toUpperCase()}]</span><span></span>`;
    item.querySelector("span:last-child").textContent = message;

    logList.prepend(item);
    while (logList.children.length > MAX_LOG_ENTRIES) {
        logList.removeChild(logList.lastChild);
    }
}

function setLiveStatus(isOnline, message) {
    const badge = document.getElementById("live-indicator");
    const text = document.getElementById("live-text");
    badge.classList.toggle("offline", !isOnline);
    text.textContent = message;
}

function showBanner(message) {
    const banner = document.getElementById("status-banner");
    if (!message) {
        banner.classList.add("hidden");
        banner.textContent = "";
        return;
    }
    banner.textContent = message;
    banner.classList.remove("hidden");
}

function setStatusTag(elementId, key, label, value, warnAt, critAt, serverName) {
    const tag = document.getElementById(elementId);
    if (!tag) {
        return;
    }

    let level = "info";
    let text = "Healthy";
    if (value >= critAt) {
        level = "crit";
        text = "Critical";
    } else if (value >= warnAt) {
        level = "warn";
        text = "Elevated";
    }

    tag.classList.remove("warn", "crit");
    if (level !== "info") {
        tag.classList.add(level);
    }
    tag.textContent = text;

    if (state.lastLevels[key] !== null && state.lastLevels[key] !== level) {
        logEvent(level, `${serverName} ${label} transitioned to ${text} (${value})`);
    }
    state.lastLevels[key] = level;
}

function renderMetrics(server, reading) {
    if (!reading) {
        return;
    }

    const hostName = server ? server.name : `host-${state.serverId}`;

    document.getElementById("metric-cpu").textContent = `${reading.cpu_percent.toFixed(1)}%`;
    document.getElementById("metric-ram").textContent = `${reading.ram_percent.toFixed(1)}%`;
    document.getElementById("metric-storage").textContent = `${reading.storage_percent.toFixed(1)}%`;
    document.getElementById("metric-response").textContent = `${Math.round(reading.response_time_ms)} ms`;
    document.getElementById("metric-uptime").textContent = formatUptime(reading.uptime_seconds);

    setStatusTag("tag-cpu", "cpu", "CPU", reading.cpu_percent, 65, 85, hostName);
    setStatusTag("tag-ram", "ram", "Memory", reading.ram_percent, 70, 85, hostName);
    setStatusTag("tag-response", "response", "Latency", reading.response_time_ms, 200, 400, hostName);

    const storageTrack = document.getElementById("storage-progress-track");
    const storageFill = document.getElementById("storage-progress-fill");
    const clampedStorage = Math.min(100, Math.max(0, reading.storage_percent));
    storageFill.style.width = `${clampedStorage}%`;
    storageTrack.setAttribute("aria-valuenow", String(Math.round(clampedStorage)));

    const scenarioSelect = document.getElementById("scenario-select");
    if (server && scenarioSelect.value !== server.scenario) {
        scenarioSelect.value = server.scenario;
    }
    updateScenarioDescription(scenarioSelect.value);

    const updatedTime = new Date(reading.timestamp).toLocaleTimeString([], { hour12: false });
    document.getElementById("last-updated").textContent = `Updated ${updatedTime}`;
}

function updateScenarioDescription(scenarioName) {
    const descEl = document.getElementById("scenario-description");
    if (descEl && state.scenarioDescriptions[scenarioName]) {
        descEl.textContent = state.scenarioDescriptions[scenarioName];
    }
}

async function fetchJson(url, options = {}) {
    const response = await fetch(url, options);
    const data = await response.json();
    if (!response.ok) {
        throw new Error(data.error || `Request failed (${response.status})`);
    }
    return data;
}

async function loadScenarios() {
    try {
        const data = await fetchJson("/api/scenarios");
        const select = document.getElementById("scenario-select");
        const current = select.value;
        select.innerHTML = "";

        (data.scenarios || []).forEach((item) => {
            state.scenarioDescriptions[item.name] = item.description;
            const option = document.createElement("option");
            option.value = item.name;
            option.textContent = item.name;
            select.appendChild(option);
        });

        if (current) {
            select.value = current;
        }
        updateScenarioDescription(select.value);
    } catch (error) {
        // Keep fallback options in HTML if /api/scenarios temporarily fails.
    }
}

async function reloadServers(selectId = null) {
    const data = await fetchJson("/api/servers");
    const select = document.getElementById("server-select");
    const servers = data.servers || [];
    select.innerHTML = "";

    servers.forEach((srv) => {
        const option = document.createElement("option");
        option.value = String(srv.id);
        option.textContent = srv.name;
        select.appendChild(option);
    });

    if (selectId && servers.some((s) => String(s.id) === String(selectId))) {
        select.value = String(selectId);
    }
    state.serverId = select.value;
}

async function refreshDashboard() {
    if (!state.serverId) {
        return;
    }

    try {
        const [metricsData, historyData] = await Promise.all([
            fetchJson(`/api/servers/${state.serverId}/metrics`),
            fetchJson(`/api/servers/${state.serverId}/history?range=${state.range}`),
        ]);

        renderMetrics(metricsData.server, metricsData.reading);
        updateCharts(historyData.readings || []);
        if (!state.paused) {
            setLiveStatus(true, "Live • 5s");
        }
        showBanner("");
    } catch (error) {
        setLiveStatus(false, "Reconnecting...");
        showBanner(`Temporary API error: ${error.message}. Retrying automatically.`);
    }
}

async function handleScenarioChange(event) {
    const scenario = event.target.value;
    try {
        const data = await fetchJson(`/api/servers/${state.serverId}/scenario`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ scenario }),
        });
        logEvent("info", `${data.server.name} profile switched to ${scenario}`);
        await refreshDashboard();
    } catch (error) {
        showBanner(`Could not change scenario: ${error.message}`);
    }
}

async function handleRestart() {
    const btn = document.getElementById("restart-btn");
    btn.disabled = true;
    btn.textContent = "Restarting...";

    try {
        const data = await fetchJson(`/api/servers/${state.serverId}/restart`, {
            method: "POST",
        });
        logEvent("warn", `${data.server.name} restarted (uptime reset to 0s)`);
        await refreshDashboard();
    } catch (error) {
        showBanner(`Restart failed: ${error.message}`);
    } finally {
        btn.disabled = false;
        btn.textContent = "Restart Host";
    }
}

function togglePause() {
    const btn = document.getElementById("pause-btn");
    state.paused = !state.paused;

    if (state.paused) {
        clearInterval(state.pollTimer);
        state.pollTimer = null;
        btn.textContent = "Resume";
        setLiveStatus(false, "Paused");
        logEvent("info", "Live polling paused");
    } else {
        btn.textContent = "Pause";
        setLiveStatus(true, "Live • 5s");
        logEvent("info", "Live polling resumed");
        refreshDashboard();
        state.pollTimer = setInterval(refreshDashboard, POLL_INTERVAL_MS);
    }
}

function handleExportCsv() {
    if (!state.serverId) {
        return;
    }
    const url = `/api/servers/${state.serverId}/export?range=${state.range}`;
    window.location.href = url;
    logEvent("info", `Exported ${state.range} CSV for host #${state.serverId}`);
}

async function handleCreateHost(event) {
    event.preventDefault();
    const input = document.getElementById("new-host-name");
    const name = input.value.trim();
    if (!name) {
        return;
    }

    try {
        const data = await fetchJson("/api/servers", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ name, scenario: "Normal" }),
        });
        input.value = "";
        document.getElementById("add-host-form").classList.add("hidden");
        state.lastLevels = { cpu: null, ram: null, response: null };
        await reloadServers(data.server.id);
        logEvent("info", `Created new host ${data.server.name}`);
        await refreshDashboard();
    } catch (error) {
        showBanner(`Could not create host: ${error.message}`);
    }
}

async function handleDeleteHost() {
    if (!state.serverId) {
        return;
    }
    const select = document.getElementById("server-select");
    const hostName = select.options[select.selectedIndex]?.text || state.serverId;

    try {
        await fetchJson(`/api/servers/${state.serverId}`, { method: "DELETE" });
        state.lastLevels = { cpu: null, ram: null, response: null };
        await reloadServers();
        logEvent("warn", `Deleted host ${hostName}`);
        await refreshDashboard();
    } catch (error) {
        showBanner(`Could not delete host: ${error.message}`);
    }
}

function bindEvents() {
    const serverSelect = document.getElementById("server-select");
    state.serverId = serverSelect.value;

    serverSelect.addEventListener("change", (event) => {
        state.serverId = event.target.value;
        state.lastLevels = { cpu: null, ram: null, response: null };
        refreshDashboard();
    });

    document.getElementById("scenario-select").addEventListener("change", handleScenarioChange);
    document.getElementById("restart-btn").addEventListener("click", handleRestart);
    document.getElementById("pause-btn").addEventListener("click", togglePause);
    document.getElementById("refresh-btn").addEventListener("click", () => {
        logEvent("info", "Manual telemetry refresh triggered");
        refreshDashboard();
    });
    document.getElementById("export-btn").addEventListener("click", handleExportCsv);

    document.getElementById("toggle-add-host-btn").addEventListener("click", () => {
        document.getElementById("add-host-form").classList.toggle("hidden");
        document.getElementById("new-host-name").focus();
    });
    document.getElementById("cancel-add-host-btn").addEventListener("click", () => {
        document.getElementById("add-host-form").classList.add("hidden");
    });
    document.getElementById("add-host-form").addEventListener("submit", handleCreateHost);
    document.getElementById("delete-host-btn").addEventListener("click", handleDeleteHost);

    document.getElementById("clear-log-btn").addEventListener("click", () => {
        document.getElementById("event-log").innerHTML = "";
    });

    document.querySelectorAll(".range-btn").forEach((button) => {
        button.addEventListener("click", () => {
            document.querySelectorAll(".range-btn").forEach((b) => b.classList.remove("active"));
            button.classList.add("active");
            state.range = button.dataset.range;
            refreshDashboard();
        });
    });
}

document.addEventListener("DOMContentLoaded", async () => {
    initCharts();
    bindEvents();
    await loadScenarios();
    logEvent("info", "Telemetry stream initialized");
    await refreshDashboard();
    state.pollTimer = setInterval(refreshDashboard, POLL_INTERVAL_MS);
});
