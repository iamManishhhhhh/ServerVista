/**
 * Chart.js configuration for ServerVista (Matrix / Black terminal theme).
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
                backgroundColor: "#000000",
                borderColor: "#1f3d1f",
                borderWidth: 1,
                titleColor: "#00ff66",
                bodyColor: "#d8ffe4",
                padding: 8,
                cornerRadius: 2,
            },
        },
        scales: {
            x: {
                ticks: {
                    color: "#5c8a6b",
                    maxTicksLimit: 6,
                    font: { family: "ui-monospace, SFMono-Regular, Menlo, monospace", size: 11 },
                },
                grid: { display: false },
                border: { color: "#142814" },
            },
            y: {
                beginAtZero: true,
                suggestedMax: suggestedMax,
                ticks: {
                    color: "#5c8a6b",
                    font: { family: "ui-monospace, SFMono-Regular, Menlo, monospace", size: 11 },
                },
                grid: {
                    color: "rgba(20, 40, 20, 0.85)",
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
                    borderColor: "#00ff66",
                    backgroundColor: "rgba(0, 255, 102, 0.08)",
                    borderWidth: 1.75,
                    tension: 0.15,
                    pointRadius: 0,
                    pointHoverRadius: 4,
                    fill: true,
                },
                {
                    label: "RAM %",
                    data: [],
                    borderColor: "#00d4aa",
                    backgroundColor: "rgba(0, 212, 170, 0.05)",
                    borderWidth: 1.75,
                    tension: 0.15,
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
                    label: "Latency (ms)",
                    data: [],
                    borderColor: "#00ff66",
                    backgroundColor: "rgba(0, 255, 102, 0.08)",
                    borderWidth: 1.75,
                    tension: 0.15,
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
