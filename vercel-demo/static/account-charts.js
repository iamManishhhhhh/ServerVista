/**
 * Chart.js configuration for ServerVista's restrained dark dashboard.
 */

let cpuRamChart = null;
let responseChart = null;
let networkChart = null;
let latencyChart = null;
let chartLibraryAvailable = false;

function formatChartTime(isoString, range) {
    const date = new Date(isoString);
    if (range === "24h") {
        return date.toLocaleString([], {
            month: "short",
            day: "2-digit",
            hour: "2-digit",
            minute: "2-digit",
            hour12: false,
        });
    }
    if (range === "1h") {
        return date.toLocaleTimeString([], {
            hour: "2-digit",
            minute: "2-digit",
            hour12: false,
        });
    }
    return date.toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false,
    });
}

function buildCommonOptions(suggestedMax = null) {
    return {
        responsive: true,
        maintainAspectRatio: false,
        animation: { duration: 150 },
        interaction: { mode: "index", intersect: false },
        plugins: {
            legend: { display: false },
            tooltip: {
                backgroundColor: "#101812",
                borderColor: "#26382B",
                borderWidth: 1,
                titleColor: "#E7EEE8",
                bodyColor: "#9AAA9D",
                padding: 10,
                cornerRadius: 4,
            },
        },
        scales: {
            x: {
                type: "linear",
                ticks: {
                    color: "#9AAA9D",
                    maxTicksLimit: 6,
                    font: { family: "ui-monospace, SFMono-Regular, Menlo, monospace", size: 11 },
                    callback: function(value) {
                        const date = new Date(Number(value));
                        if (!Number.isFinite(date.getTime())) {
                            return "";
                        }
                        return formatChartTime(date.toISOString(), "15m");
                    },
                },
                grid: { display: false },
                border: { color: "#26382B" },
            },
            y: {
                beginAtZero: true,
                suggestedMax: suggestedMax,
                ticks: {
                    color: "#9AAA9D",
                    font: { family: "ui-monospace, SFMono-Regular, Menlo, monospace", size: 11 },
                },
                grid: {
                    color: "rgba(38, 56, 43, 0.58)",
                },
                border: { display: false },
            },
        },
    };
}

function showChartMessage(message) {
    ["cpu-ram-empty", "response-empty", "network-empty", "latency-empty"].forEach((id) => {
        const el = document.getElementById(id);
        if (!el) {
            return;
        }
        el.textContent = message;
        el.classList.remove("hidden");
    });
}

function initCharts() {
    if (typeof Chart === "undefined") {
        chartLibraryAvailable = false;
        showChartMessage("Chart.js failed to load (offline or CDN blocked). Live metric cards remain active.");
        return;
    }

    chartLibraryAvailable = true;

    const cpuRamCtx = document.getElementById("cpu-ram-chart").getContext("2d");
    cpuRamChart = new Chart(cpuRamCtx, {
        type: "line",
        data: {
            labels: [],
            datasets: [
                {
                    label: "CPU %",
                    data: [],
                    borderColor: "#45D879",
                    backgroundColor: "rgba(69, 216, 121, 0.055)",
                    borderWidth: 1.75,
                    tension: 0.2,
                    pointRadius: 0,
                    pointHoverRadius: 4,
                    spanGaps: false,
                    fill: true,
                },
                {
                    label: "RAM %",
                    data: [],
                    borderColor: "#8CBB99",
                    backgroundColor: "rgba(140, 187, 153, 0.035)",
                    borderWidth: 1.75,
                    tension: 0.2,
                    pointRadius: 0,
                    pointHoverRadius: 4,
                    spanGaps: false,
                    fill: true,
                },
            ],
        },
        options: buildCommonOptions(100),
    });

    const responseCtx = document.getElementById("response-chart").getContext("2d");
    responseChart = new Chart(responseCtx, {
        type: "line",
        data: {
            labels: [],
            datasets: [
                {
                    label: "Disk %",
                    data: [],
                    borderColor: "#45D879",
                    backgroundColor: "rgba(69, 216, 121, 0.055)",
                    borderWidth: 1.75,
                    tension: 0.2,
                    pointRadius: 0,
                    pointHoverRadius: 4,
                    spanGaps: false,
                    fill: true,
                },
            ],
        },
        options: buildCommonOptions(100),
    });

    const networkCtx = document.getElementById("network-chart").getContext("2d");
    networkChart = new Chart(networkCtx, {
        type: "line",
        data: {
            labels: [],
            datasets: [
                {label: "Download Mbps", data: [], borderColor: "#45D879", backgroundColor: "rgba(69, 216, 121, 0.055)", borderWidth: 1.75, tension: 0.2, pointRadius: 0, pointHoverRadius: 4, spanGaps: false, fill: true},
                {label: "Upload Mbps", data: [], borderColor: "#9B8DC8", backgroundColor: "rgba(155, 141, 200, 0.035)", borderWidth: 1.75, tension: 0.2, pointRadius: 0, pointHoverRadius: 4, spanGaps: false, fill: true},
            ],
        },
        options: buildCommonOptions(),
    });

    const latencyCtx = document.getElementById("latency-chart").getContext("2d");
    latencyChart = new Chart(latencyCtx, {
        type: "line",
        data: {
            labels: [],
            datasets: [
                {label: "Agent response ms", data: [], borderColor: "#7FAFC4", backgroundColor: "rgba(127, 175, 196, 0.045)", borderWidth: 1.75, tension: 0.3, pointRadius: 0, pointHoverRadius: 5, spanGaps: false, fill: true},
            ],
        },
        options: buildCommonOptions(),
    });
}

function updateCharts(readings, range = "15m") {
    if (!chartLibraryAvailable || !cpuRamChart || !responseChart || !networkChart || !latencyChart) {
        return;
    }

    const cpuRamEmpty = document.getElementById("cpu-ram-empty");
    const responseEmpty = document.getElementById("response-empty");
    const networkEmpty = document.getElementById("network-empty");
    const latencyEmpty = document.getElementById("latency-empty");
    const hasEnoughHistory = readings.length >= 2;

    if (!hasEnoughHistory) {
        showChartMessage("Collecting real telemetry… The connected agent sends a reading every 15 seconds.");
    } else {
        if (cpuRamEmpty) cpuRamEmpty.classList.add("hidden");
        if (responseEmpty) responseEmpty.classList.add("hidden");
        if (networkEmpty) networkEmpty.classList.add("hidden");
        if (latencyEmpty) latencyEmpty.classList.add("hidden");
    }

    const points = readings
        .map((item) => {
            const timestamp = new Date(item.timestamp).getTime();
            if (!Number.isFinite(timestamp)) {
                return null;
            }
            return { timestamp, item };
        })
        .filter((point) => point !== null);

    const tickCallback = function(value) {
        const date = new Date(Number(value));
        if (!Number.isFinite(date.getTime())) {
            return "";
        }
        return formatChartTime(date.toISOString(), range);
    };
    cpuRamChart.options.scales.x.ticks.callback = tickCallback;
    responseChart.options.scales.x.ticks.callback = tickCallback;
    networkChart.options.scales.x.ticks.callback = tickCallback;
    latencyChart.options.scales.x.ticks.callback = tickCallback;

    const cpuData = points.map((point) => ({
        x: point.timestamp,
        y: normalizeChartMetric(point.item.cpu_percent),
    }));
    const ramData = points.map((point) => ({
        x: point.timestamp,
        y: normalizeChartMetric(point.item.ram_percent),
    }));
    const responseData = points.map((point) => ({
        x: point.timestamp,
        y: normalizeChartMetric(point.item.disk_percent),
    }));
    const downloadData = points.map((point) => ({
        x: point.timestamp,
        y: normalizeChartMetric(point.item.network_download_mbps),
    }));
    const uploadData = points.map((point) => ({
        x: point.timestamp,
        y: normalizeChartMetric(point.item.network_upload_mbps),
    }));
    const latencyData = points.map((point) => ({
        x: point.timestamp,
        y: normalizeChartMetric(point.item.response_time_ms),
    }));

    cpuRamChart.data.labels = [];
    cpuRamChart.data.datasets[0].data = cpuData;
    cpuRamChart.data.datasets[1].data = ramData;
    cpuRamChart.update();

    responseChart.data.labels = [];
    responseChart.data.datasets[0].data = responseData;
    responseChart.update();

    networkChart.data.labels = [];
    networkChart.data.datasets[0].data = downloadData;
    networkChart.data.datasets[1].data = uploadData;
    networkChart.update();

    latencyChart.data.labels = [];
    latencyChart.data.datasets[0].data = latencyData;
    latencyChart.update();
}

function normalizeChartMetric(value) {
    if (typeof value !== "number" || !Number.isFinite(value)) {
        return null;
    }
    return value;
}
