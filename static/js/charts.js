/**
 * Chart.js configuration for ServerVista (Dark Navy / Cyan / Purple).
 */

let cpuRamChart = null;
let responseChart = null;

function formatChartTime(isoString) {
    const date = new Date(isoString);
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
                backgroundColor: "#0e1525",
                borderColor: "#2d3b52",
                borderWidth: 1,
                titleColor: "#e2e8f0",
                bodyColor: "#cbd5e1",
                padding: 8,
                cornerRadius: 4,
            },
        },
        scales: {
            x: {
                ticks: {
                    color: "#64748b",
                    maxTicksLimit: 6,
                    font: { family: "ui-monospace, SFMono-Regular, Menlo, monospace", size: 11 },
                },
                grid: { display: false },
                border: { color: "#1e293b" },
            },
            y: {
                beginAtZero: true,
                suggestedMax: suggestedMax,
                ticks: {
                    color: "#64748b",
                    font: { family: "ui-monospace, SFMono-Regular, Menlo, monospace", size: 11 },
                },
                grid: {
                    color: "rgba(30, 41, 59, 0.7)",
                },
                border: { display: false },
            },
        },
    };
}

function initCharts() {
    if (typeof Chart === "undefined") {
        return;
    }

    const cpuRamCtx = document.getElementById("cpu-ram-chart").getContext("2d");
    cpuRamChart = new Chart(cpuRamCtx, {
        type: "line",
        data: {
            labels: [],
            datasets: [
                {
                    label: "CPU %",
                    data: [],
                    borderColor: "#22d3ee",
                    backgroundColor: "rgba(34, 211, 238, 0.08)",
                    borderWidth: 1.75,
                    tension: 0.2,
                    pointRadius: 0,
                    pointHoverRadius: 4,
                    fill: true,
                },
                {
                    label: "RAM %",
                    data: [],
                    borderColor: "#a855f7",
                    backgroundColor: "rgba(168, 85, 247, 0.06)",
                    borderWidth: 1.75,
                    tension: 0.2,
                    pointRadius: 0,
                    pointHoverRadius: 4,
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
                    label: "App Response Time (ms)",
                    data: [],
                    borderColor: "#a855f7",
                    backgroundColor: "rgba(168, 85, 247, 0.08)",
                    borderWidth: 1.75,
                    tension: 0.2,
                    pointRadius: 0,
                    pointHoverRadius: 4,
                    fill: true,
                },
            ],
        },
        options: buildCommonOptions(),
    });
}

function updateCharts(readings) {
    const cpuRamEmpty = document.getElementById("cpu-ram-empty");
    const responseEmpty = document.getElementById("response-empty");
    const hasEnoughHistory = readings.length >= 2;

    if (cpuRamEmpty) {
        cpuRamEmpty.classList.toggle("hidden", hasEnoughHistory);
    }
    if (responseEmpty) {
        responseEmpty.classList.toggle("hidden", hasEnoughHistory);
    }

    if (!cpuRamChart || !responseChart) {
        return;
    }

    const labels = readings.map((item) => formatChartTime(item.timestamp));

    cpuRamChart.data.labels = labels;
    cpuRamChart.data.datasets[0].data = readings.map((item) => item.cpu_percent);
    cpuRamChart.data.datasets[1].data = readings.map((item) => item.ram_percent);
    cpuRamChart.update();

    responseChart.data.labels = labels;
    responseChart.data.datasets[0].data = readings.map((item) => item.response_time_ms);
    responseChart.update();
}
