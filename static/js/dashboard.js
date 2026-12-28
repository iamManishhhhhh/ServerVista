/**
 * Dashboard controller for ServerVista.
 *
 * Polls the Flask REST API every 5 seconds, updates the five metric cards
 * and charts, and handles server selection, scenario changes, history ranges,
 * and simulated restarts.
 */

const POLL_INTERVAL_MS = 5000;

const state = {
    serverId: null,
    range: "15m",
    pollTimer: null,
    scenarioDescriptions: {},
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

function setStatusTag(elementId, value, warnAt, critAt) {
    const tag = document.getElementById(elementId);
    if (!tag) {
        return;
    }
    tag.classList.remove("warn", "crit");
    if (value >= critAt) {
        tag.textContent = "Critical";
        tag.classList.add("crit");
    } else if (value >= warnAt) {
        tag.textContent = "Elevated";
        tag.classList.add("warn");
    } else {
        tag.textContent = "Healthy";
    }
}

function renderMetrics(server, reading) {
    if (!reading) {
        return;
    }

    document.getElementById("metric-cpu").textContent = `${reading.cpu_percent.toFixed(1)}%`;
    document.getElementById("metric-ram").textContent = `${reading.ram_percent.toFixed(1)}%`;
    document.getElementById("metric-storage").textContent = `${reading.storage_percent.toFixed(1)}%`;
    document.getElementById("metric-response").textContent = `${Math.round(reading.response_time_ms)} ms`;
    document.getElementById("metric-uptime").textContent = formatUptime(reading.uptime_seconds);

    setStatusTag("tag-cpu", reading.cpu_percent, 65, 85);
    setStatusTag("tag-ram", reading.ram_percent, 70, 85);
    setStatusTag("tag-response", reading.response_time_ms, 200, 400);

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

async function fetchJson(url, options = {}) {
    const response = await fetch(url, options);
    const data = await response.json();
    if (!response.ok) {
        throw new Error(data.error || `Request failed (${response.status})`);
    }
    return data;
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
        setLiveStatus(true, "Live • 5s polling");
        showBanner("");
    } catch (error) {
        setLiveStatus(false, "Reconnecting...");
        showBanner(`Temporary API error: ${error.message}. Retrying automatically.`);
    }
}

async function handleScenarioChange(event) {
    const scenario = event.target.value;
    try {
        await fetchJson(`/api/servers/${state.serverId}/scenario`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ scenario }),
        });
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
        await fetchJson(`/api/servers/${state.serverId}/restart`, {
            method: "POST",
        });
        await refreshDashboard();
    } catch (error) {
        showBanner(`Restart failed: ${error.message}`);
    } finally {
        btn.disabled = false;
        btn.textContent = "Simulate Restart";
    }
}

function bindEvents() {
    const serverSelect = document.getElementById("server-select");
    state.serverId = serverSelect.value;

    serverSelect.addEventListener("change", (event) => {
        state.serverId = event.target.value;
        refreshDashboard();
    });

    document
        .getElementById("scenario-select")
        .addEventListener("change", handleScenarioChange);

    document
        .getElementById("restart-btn")
        .addEventListener("click", handleRestart);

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
    await refreshDashboard();
    state.pollTimer = setInterval(refreshDashboard, POLL_INTERVAL_MS);
});
