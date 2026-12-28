/**
 * Dashboard controller for ServerVista (Real System Telemetry).
 *
 * Polls `/api/metrics` and `/api/history` every 5 seconds, updates live
 * metric cards and Chart.js graphs, and handles unavailable (null) values
 * cleanly with "N/A".
 */

const POLL_INTERVAL_MS = 5000;

const state = {
    range: "15m",
    pollTimer: null,
};

function formatBytesToGB(bytes) {
    if (bytes === null || bytes === undefined) {
        return null;
    }
    return (bytes / (1024 ** 3)).toFixed(1);
}

function formatUptime(totalSeconds) {
    if (totalSeconds === null || totalSeconds === undefined) {
        return "N/A";
    }
    const seconds = Math.max(0, Number(totalSeconds));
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
    tag.classList.remove("warn", "crit", "neutral");

    if (value === null || value === undefined) {
        tag.textContent = "Unavailable";
        tag.classList.add("neutral");
        return;
    }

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

function renderMetrics(system, reading) {
    if (system && system.hostname) {
        document.getElementById("system-hostname").textContent = system.hostname;
    }
    if (!reading) {
        return;
    }

    // CPU
    const cpuEl = document.getElementById("metric-cpu");
    const cpuSub = document.getElementById("sub-cpu");
    if (reading.cpu_percent === null || reading.cpu_percent === undefined) {
        cpuEl.textContent = "N/A";
        cpuSub.textContent = "Unavailable from OS";
    } else {
        cpuEl.textContent = `${reading.cpu_percent.toFixed(1)}%`;
        cpuSub.textContent = "Processor utilization";
    }
    setStatusTag("tag-cpu", reading.cpu_percent, 65, 85);

    // RAM
    const ramEl = document.getElementById("metric-ram");
    const ramSub = document.getElementById("sub-ram");
    if (reading.ram_percent === null || reading.ram_percent === undefined) {
        ramEl.textContent = "N/A";
        ramSub.textContent = "Unavailable from OS";
    } else {
        ramEl.textContent = `${reading.ram_percent.toFixed(1)}%`;
        const usedGb = formatBytesToGB(reading.ram_used_bytes);
        const totalGb = formatBytesToGB(reading.ram_total_bytes);
        ramSub.textContent = usedGb && totalGb ? `${usedGb} / ${totalGb} GB` : "Memory utilization";
    }
    setStatusTag("tag-ram", reading.ram_percent, 70, 85);

    // Disk
    const diskEl = document.getElementById("metric-disk");
    const diskSub = document.getElementById("sub-disk");
    const diskTrack = document.getElementById("disk-progress-track");
    const diskFill = document.getElementById("disk-progress-fill");
    if (reading.disk_percent === null || reading.disk_percent === undefined) {
        diskEl.textContent = "N/A";
        diskSub.textContent = "Unavailable from OS";
        diskFill.style.width = "0%";
        diskTrack.setAttribute("aria-valuenow", "0");
    } else {
        diskEl.textContent = `${reading.disk_percent.toFixed(1)}%`;
        const clampedDisk = Math.min(100, Math.max(0, reading.disk_percent));
        diskFill.style.width = `${clampedDisk}%`;
        diskTrack.setAttribute("aria-valuenow", String(Math.round(clampedDisk)));
        const usedGb = formatBytesToGB(reading.disk_used_bytes);
        const totalGb = formatBytesToGB(reading.disk_total_bytes);
        diskSub.textContent = usedGb && totalGb ? `${usedGb} / ${totalGb} GB` : "Filesystem usage";
    }

    // Application Response Time
    const respEl = document.getElementById("metric-response");
    const respSub = document.getElementById("sub-response");
    if (reading.response_time_ms === null || reading.response_time_ms === undefined) {
        respEl.textContent = "N/A";
        respSub.textContent = "Measurement unavailable";
    } else {
        respEl.textContent = `${reading.response_time_ms.toFixed(2)} ms`;
        respSub.textContent = "Local Flask /api/health";
    }
    setStatusTag("tag-response", reading.response_time_ms, 50, 200);

    // OS Uptime
    const uptimeEl = document.getElementById("metric-uptime");
    const uptimeSub = document.getElementById("sub-uptime");
    uptimeEl.textContent = formatUptime(reading.uptime_seconds);
    uptimeSub.textContent = reading.uptime_seconds === null ? "Unavailable from OS" : "Operating system uptime";

    // Timestamp
    const updatedTime = new Date(reading.timestamp).toLocaleTimeString([], { hour12: false });
    document.getElementById("last-updated").textContent = `Updated ${updatedTime}`;
}

async function fetchJson(url) {
    const response = await fetch(url);
    const data = await response.json();
    if (!response.ok) {
        throw new Error(data.error || `Request failed (${response.status})`);
    }
    return data;
}

async function refreshDashboard() {
    try {
        const [metricsData, historyData] = await Promise.all([
            fetchJson("/api/metrics"),
            fetchJson(`/api/history?range=${state.range}`),
        ]);

        renderMetrics(metricsData.system, metricsData.reading);
        updateCharts(historyData.readings || []);
        setLiveStatus(true, "Live • 5s");
        showBanner("");
    } catch (error) {
        setLiveStatus(false, "Disconnected");
        showBanner(`Cannot reach ServerVista API: ${error.message}. Retrying every 5s.`);
    }
}

function bindEvents() {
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
    await refreshDashboard();
    state.pollTimer = setInterval(refreshDashboard, POLL_INTERVAL_MS);
});
