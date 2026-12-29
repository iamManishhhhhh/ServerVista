/**
 * Subtle, low-CPU Matrix rain background for ServerVista.
 * Supports live enable/disable toggling and respects prefers-reduced-motion.
 */

document.addEventListener("DOMContentLoaded", () => {
    const canvas = document.getElementById("matrix-bg");
    if (!canvas) {
        return;
    }

    const ctx = canvas.getContext("2d");
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const chars = "01";
    const fontSize = 14;
    let columns = 0;
    let drops = [];
    let rafId = null;
    let lastFrame = 0;

    function resize() {
        canvas.width = window.innerWidth;
        canvas.height = window.innerHeight;
        columns = Math.floor(canvas.width / fontSize);
        drops = Array.from({ length: columns }, () => Math.floor(Math.random() * -30));
    }

    function draw(now) {
        if (reducedMotion.matches || localStorage.getItem("servervista_matrix_rain") === "off") {
            rafId = null;
            return;
        }
        if (now - lastFrame > 70) {
            lastFrame = now;
            ctx.fillStyle = "rgba(5, 8, 5, 0.12)";
            ctx.fillRect(0, 0, canvas.width, canvas.height);

            ctx.fillStyle = "#00FF41";
            ctx.font = `${fontSize}px ui-monospace, monospace`;

            for (let i = 0; i < drops.length; i++) {
                const text = chars[Math.floor(Math.random() * chars.length)];
                ctx.fillText(text, i * fontSize, drops[i] * fontSize);
                if (drops[i] * fontSize > canvas.height && Math.random() > 0.975) {
                    drops[i] = 0;
                }
                drops[i]++;
            }
        }
        rafId = requestAnimationFrame(draw);
    }

    function syncAnimation() {
        const disabled = reducedMotion.matches || localStorage.getItem("servervista_matrix_rain") === "off";
        canvas.classList.toggle("hidden", disabled);
        if (disabled) {
            if (rafId !== null) {
                cancelAnimationFrame(rafId);
                rafId = null;
            }
        } else if (rafId === null) {
            resize();
            rafId = requestAnimationFrame(draw);
        }
    }

    window.setMatrixRainEnabled = function (enabled) {
        localStorage.setItem("servervista_matrix_rain", enabled ? "on" : "off");
        syncAnimation();
    };

    window.addEventListener("resize", resize);
    reducedMotion.addEventListener("change", syncAnimation);
    syncAnimation();
});
