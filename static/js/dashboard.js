/**
 * Dashboard controller for ServerVista (Real System Telemetry).
 *
 * Uses chained timeouts (never overlapping requests), AbortController timeouts,
 * and request sequence numbers so stale or out-of-order responses never
 * overwrite newer history selections.
 */

const POLL_INTERVAL_MS = 5000;
const REQUEST_TIMEOUT_MS = 4500;

const state = {
    range: "15m",
    pollTimer: null,
    requestSeq: 0,
    activeController: null,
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

function setStatusState(mode, message) {
    const badge = document.getElementById("live-indicator");
    const text = document.getElementById("live-text");
    badge.classList.remove("offline", "stale");
    if (mode === "stale") {
        badge.classList.add("stale");
    } else if (mode === "disconnected") {
        badge.classList.add("offline");
    }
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
        const subtitle = document.getElementById("system-overview-subtitle");
        if (subtitle) {
            const coresText = system.cpu_cores_logical
                ? `${system.cpu_cores_logical} logical cores`
                : (system.cpu_cores_physical ? `${system.cpu_cores_physical} physical cores` : "Cores N/A");
            subtitle.textContent = `${system.os} ${system.os_release} • ${system.architecture} • ${coresText} • Disk ${system.disk_mount}`;
        }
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
        const availableGb = formatBytesToGB(reading.ram_available_bytes);
        const totalGb = formatBytesToGB(reading.ram_total_bytes);
        ramSub.textContent = availableGb !== null && totalGb !== null
            ? `${availableGb} GB available / ${totalGb} GB total`
            : "Memory utilization";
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
        respSub.textContent = "In-process Flask /api/health";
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

async function fetchJsonWithTimeout(url, signal, options = {}) {
    const response = await fetch(url, { ...options, signal });
    const data = await response.json();
    if (!response.ok) {
        throw new Error(data.error || `Request failed (${response.status})`);
    }
    return data;
}

function scheduleNextPoll() {
    clearTimeout(state.pollTimer);
    state.pollTimer = setTimeout(runPollCycle, POLL_INTERVAL_MS);
}

async function refreshPrivacy() {
    try {
        const data = await fetchJsonWithTimeout("/api/privacy", new AbortController().signal);
        const gate = document.getElementById("consent-gate");
        const badge = document.getElementById("privacy-status-badge");
        const pauseBtn = document.getElementById("pause-resume-btn");
        const catList = document.getElementById("privacy-categories");
        const storageInfo = document.getElementById("privacy-storage-info");

        if (gate) {
            gate.classList.toggle("hidden", data.consent_status !== "pending");
        }
        if (badge) {
            if (data.consent_status === "declined") {
                badge.textContent = "Declined";
            } else if (data.monitoring_paused) {
                badge.textContent = "Paused";
            } else if (data.consent_status === "allowed") {
                badge.textContent = "Active";
            } else {
                badge.textContent = "Pending";
            }
        }
        if (pauseBtn) {
            pauseBtn.textContent = data.monitoring_paused ? "Resume Monitoring" : "Pause Monitoring";
            pauseBtn.disabled = data.consent_status !== "allowed";
        }
        if (catList && Array.isArray(data.collected_categories)) {
            catList.innerHTML = "";
            data.collected_categories.forEach((item) => {
                const li = document.createElement("li");
                li.textContent = item;
                catList.appendChild(li);
            });
        }
        if (storageInfo) {
            storageInfo.textContent = `Stored locally in ${data.storage_location} • ${data.retention_hours}h retention • ${data.collection_interval_seconds}s interval`;
        }
        const consentRetention = document.getElementById("consent-retention-text");
        if (consentRetention) {
            consentRetention.textContent = `Stored locally in ${data.storage_location} and automatically pruned after ${data.retention_hours} hours.`;
        }
        return data;
    } catch (error) {
        return null;
    }
}

async function refreshDashboard() {
    if (state.activeController) {
        state.activeController.abort();
    }

    const controller = new AbortController();
    state.activeController = controller;
    const timeoutId = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
    const seq = ++state.requestSeq;
    const selectedRange = state.range;

    try {
        const [metricsResult, historyResult] = await Promise.allSettled([
            fetchJsonWithTimeout("/api/metrics", controller.signal),
            fetchJsonWithTimeout(`/api/history?range=${selectedRange}`, controller.signal),
        ]);

        if (seq !== state.requestSeq) {
            return;
        }

        if (metricsResult.status === "rejected") {
            throw metricsResult.reason;
        }

        const metricsData = metricsResult.value;
        renderMetrics(metricsData.system, metricsData.reading);

        if (historyResult.status === "fulfilled") {
            updateCharts(historyResult.value.readings || [], selectedRange);
        }

        if (metricsData.status === "consent_required") {
            setStatusState("stale", "Consent Required");
            showBanner("Monitoring is disabled until you allow collection in Privacy Settings.");
        } else if (metricsData.status === "paused") {
            setStatusState("stale", "Paused");
            showBanner("Monitoring is paused. Resume anytime from Privacy Settings.");
        } else if (metricsData.is_stale) {
            setStatusState("stale", "Stale");
            showBanner(
                `Telemetry collection appears paused (latest reading is ${Math.round(metricsData.age_seconds)}s old).`
            );
        } else if (historyResult.status === "rejected") {
            setStatusState("live", "Live • 5s");
            showBanner(`Live metrics active, but history failed to load (${historyResult.reason.message}).`);
        } else {
            setStatusState("live", "Live • 5s");
            showBanner("");
        }
    } catch (error) {
        if (seq !== state.requestSeq) {
            return;
        }
        setStatusState("disconnected", "Disconnected");
        const reason = error.name === "AbortError" ? "Request timed out" : error.message;
        showBanner(`Cannot reach ServerVista API (${reason}). Retrying automatically.`);
    } finally {
        clearTimeout(timeoutId);
        controller.abort();
        if (state.activeController === controller) {
            state.activeController = null;
        }
    }
}

async function runPollCycle() {
    const pending = refreshDashboard();
    const seq = state.requestSeq;
    await pending;
    if (seq === state.requestSeq) scheduleNextPoll();
}

function bindEvents() {
    document.querySelectorAll(".range-btn").forEach((button) => {
        button.addEventListener("click", async () => {
            document.querySelectorAll(".range-btn").forEach((b) => {
                b.classList.remove("active");
                b.setAttribute("aria-pressed", "false");
            });
            button.classList.add("active");
            button.setAttribute("aria-pressed", "true");
            state.range = button.dataset.range;
            clearTimeout(state.pollTimer);
            await runPollCycle();
        });
    });

    const exportBtn = document.getElementById("export-btn");
    if (exportBtn) {
        exportBtn.addEventListener("click", () => {
            window.location.href = `/api/history/export?range=${state.range}`;
        });
    }

    const privacyToggle = document.getElementById("privacy-toggle-btn");
    const privacyPanel = document.getElementById("privacy-panel");
    if (privacyToggle && privacyPanel) {
        privacyToggle.addEventListener("click", () => {
            const isHidden = privacyPanel.classList.toggle("hidden");
            privacyToggle.setAttribute("aria-expanded", String(!isHidden));
        });
    }

    async function withBusyButton(button, fn) {
        if (!button || button.disabled) {
            return;
        }
        button.disabled = true;
        try {
            await fn();
        } catch (error) {
            showBanner(`Action failed: ${error.message}`);
        } finally {
            button.disabled = false;
        }
    }

    async function setConsent(choice, button) {
        await withBusyButton(button, async () => {
            await fetchJsonWithTimeout("/api/privacy/consent", new AbortController().signal, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ consent: choice }),
            });
            await refreshPrivacy();
            await refreshDashboard();
        });
    }

    document.getElementById("consent-allow-btn")?.addEventListener("click", (e) => setConsent("allowed", e.currentTarget));
    document.getElementById("consent-decline-btn")?.addEventListener("click", (e) => setConsent("declined", e.currentTarget));
    document.getElementById("panel-allow-btn")?.addEventListener("click", (e) => setConsent("allowed", e.currentTarget));
    document.getElementById("panel-decline-btn")?.addEventListener("click", (e) => setConsent("declined", e.currentTarget));

    document.getElementById("pause-resume-btn")?.addEventListener("click", async (e) => {
        const btn = e.currentTarget;
        const isPaused = btn.textContent.includes("Resume");
        await withBusyButton(btn, async () => {
            await fetchJsonWithTimeout(isPaused ? "/api/privacy/resume" : "/api/privacy/pause", new AbortController().signal, {
                method: "POST",
            });
            await refreshPrivacy();
            await refreshDashboard();
        });
    });

    document.getElementById("delete-history-btn")?.addEventListener("click", async (e) => {
        if (!window.confirm("Delete all stored telemetry history? New readings will still appear every 5 seconds if monitoring is active.")) {
            return;
        }
        await withBusyButton(e.currentTarget, async () => {
            await fetchJsonWithTimeout("/api/history", new AbortController().signal, { method: "DELETE" });
            await refreshDashboard();
        });
    });

    document.getElementById("pause-delete-btn")?.addEventListener("click", async (e) => {
        if (!window.confirm("Pause monitoring and delete all stored telemetry history?")) {
            return;
        }
        await withBusyButton(e.currentTarget, async () => {
            await fetchJsonWithTimeout("/api/privacy/pause", new AbortController().signal, { method: "POST" });
            await fetchJsonWithTimeout("/api/history", new AbortController().signal, { method: "DELETE" });
            await refreshPrivacy();
            await refreshDashboard();
        });
    });

    const matrixBtn = document.getElementById("toggle-matrix-btn");
    if (matrixBtn) {
        const updateMatrixLabel = () => {
            const isOff = localStorage.getItem("servervista_matrix_rain") === "off";
            matrixBtn.textContent = isOff ? "Enable Matrix Rain" : "Disable Matrix Rain";
        };
        updateMatrixLabel();
        matrixBtn.addEventListener("click", () => {
            const isOff = localStorage.getItem("servervista_matrix_rain") === "off";
            if (window.setMatrixRainEnabled) {
                window.setMatrixRainEnabled(isOff);
            } else {
                localStorage.setItem("servervista_matrix_rain", isOff ? "on" : "off");
                document.getElementById("matrix-bg")?.classList.toggle("hidden", !isOff);
            }
            updateMatrixLabel();
        });
    }
}

document.addEventListener("DOMContentLoaded", async () => {
    initCharts();
    bindEvents();
    await refreshPrivacy();
    await runPollCycle();
});
