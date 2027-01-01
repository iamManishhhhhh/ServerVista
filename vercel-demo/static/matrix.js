document.addEventListener('DOMContentLoaded', () => {
  const canvas = document.getElementById('matrix-bg');
  const button = document.getElementById('rain');
  const note = document.getElementById('rain-note');
  if (!canvas) return;

  const ctx = canvas.getContext('2d');
  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const key = 'servervista_matrix_rain';
  let enabled = true;
  try { enabled = localStorage.getItem(key) !== 'off'; } catch (_) {}
  let frame = null, lastFrame = 0, drops = [];
  const fontSize = 14;

  function resize() {
    canvas.width = window.innerWidth;
    canvas.height = window.innerHeight;
    drops = Array.from({length: Math.floor(canvas.width / fontSize)},
      () => Math.floor(Math.random() * -30));
  }

  function draw(now) {
    if (!enabled || motion.matches || !ctx) { frame = null; return; }
    if (now - lastFrame > 70) {
      lastFrame = now;
      ctx.fillStyle = 'rgba(5, 8, 5, 0.12)';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = '#00ff41';
      ctx.font = fontSize + 'px ui-monospace, monospace';
      drops.forEach((drop, i) => {
        ctx.fillText(Math.random() < 0.5 ? '0' : '1', i * fontSize, drop * fontSize);
        drops[i] = drop * fontSize > canvas.height && Math.random() > 0.975 ? 0 : drop + 1;
      });
    }
    frame = requestAnimationFrame(draw);
  }

  function sync() {
    const available = Boolean(ctx) && !motion.matches;
    const running = enabled && available;
    canvas.classList.toggle('hidden', !running);
    if (button) {
      button.disabled = !available;
      button.textContent = 'Matrix rain: ' + (running ? 'On' : 'Off');
      button.setAttribute('aria-pressed', String(running));
    }
    if (note) note.textContent = motion.matches ? 'Animation is off because reduced motion is enabled.' :
      !ctx ? 'Canvas animation is unavailable in this browser.' : 'Decorative background animation.';
    if (!running && frame !== null) { cancelAnimationFrame(frame); frame = null; }
    if (running && frame === null) { resize(); lastFrame = 0; frame = requestAnimationFrame(draw); }
  }

  if (button) button.addEventListener('click', () => {
    enabled = !enabled;
    try { localStorage.setItem(key, enabled ? 'on' : 'off'); } catch (_) {}
    sync();
  });
  window.setMatrixRainEnabled = nextEnabled => {
    enabled = Boolean(nextEnabled);
    try { localStorage.setItem(key, enabled ? 'on' : 'off'); } catch (_) {}
    sync();
  };
  window.addEventListener('resize', resize);
  motion.addEventListener('change', sync);
  sync();
});
