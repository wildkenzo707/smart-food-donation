// charts.js — Clean, dependency-free HTML5 Canvas charts for dashboards
// Works 100% offline with crisp retina scaling.

function prepareCanvas(canvasId) {
  const canvas = document.getElementById(canvasId);
  if (!canvas) return null;
  const ctx = canvas.getContext('2d');
  const dpr = window.devicePixelRatio || 1;
  const rect = canvas.getBoundingClientRect();
  const width = rect.width || 420;
  const height = Number(canvas.getAttribute('height')) || 220;
  canvas.width = width * dpr;
  canvas.height = height * dpr;
  canvas.style.height = height + 'px';
  ctx.scale(dpr, dpr);
  return { ctx, width, height };
}

function drawBarChart(canvasId, labels, values, colors) {
  const setup = prepareCanvas(canvasId);
  if (!setup) return;
  const { ctx, width, height } = setup;

  const padLeft = 36;
  const padRight = 18;
  const padTop = 24;
  const padBottom = 42;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;

  const maxVal = Math.max(1, ...values);

  // Grid lines
  ctx.strokeStyle = '#E6E1D6';
  ctx.lineWidth = 1;
  ctx.font = '11px system-ui, -apple-system, sans-serif';
  ctx.fillStyle = '#6E7B74';
  const ticks = Math.min(4, maxVal);
  for (let i = 0; i <= ticks; i++) {
    const val = Math.round((maxVal * i) / (ticks || 1));
    const y = padTop + plotH - (val / maxVal) * plotH;
    ctx.beginPath();
    ctx.moveTo(padLeft, y);
    ctx.lineTo(width - padRight, y);
    ctx.stroke();
    ctx.textAlign = 'right';
    ctx.fillText(val, padLeft - 8, y + 4);
  }

  // Bars
  const slotW = plotW / labels.length;
  const barW = Math.min(54, slotW * 0.56);

  labels.forEach((label, idx) => {
    const v = values[idx] || 0;
    const barH = (v / maxVal) * plotH;
    const x = padLeft + slotW * idx + (slotW - barW) / 2;
    const y = padTop + plotH - barH;

    ctx.fillStyle = colors[idx % colors.length];
    const r = Math.min(6, barH / 2);
    ctx.beginPath();
    ctx.moveTo(x, y + barH);
    ctx.lineTo(x, y + r);
    ctx.quadraticCurveTo(x, y, x + r, y);
    ctx.lineTo(x + barW - r, y);
    ctx.quadraticCurveTo(x + barW, y, x + barW, y + r);
    ctx.lineTo(x + barW, y + barH);
    ctx.closePath();
    ctx.fill();

    // Value label
    ctx.fillStyle = '#1E2923';
    ctx.font = 'bold 12px system-ui, -apple-system, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(v, x + barW / 2, Math.max(14, y - 6));

    // X-axis label
    ctx.fillStyle = '#4D5B53';
    ctx.font = '11px system-ui, -apple-system, sans-serif';
    const shortLabel = label.length > 14 ? label.slice(0, 12) + '..' : label;
    ctx.fillText(shortLabel, x + barW / 2, height - 16);
  });
}

function drawDonutChart(canvasId, labels, values, colors) {
  const setup = prepareCanvas(canvasId);
  if (!setup) return;
  const { ctx, width, height } = setup;

  const total = values.reduce((acc, v) => acc + v, 0);
  const cx = width * 0.34;
  const cy = height / 2;
  const radius = Math.min(width * 0.24, height * 0.38);
  const innerRadius = radius * 0.6;

  if (total === 0) {
    ctx.fillStyle = '#E6E1D6';
    ctx.beginPath();
    ctx.arc(cx, cy, radius, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#FFFFFF';
    ctx.beginPath();
    ctx.arc(cx, cy, innerRadius, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#6E7B74';
    ctx.font = '12px system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('No data', cx, cy + 4);
    return;
  }

  let startAngle = -Math.PI / 2;
  values.forEach((v, idx) => {
    const slice = (v / total) * Math.PI * 2;
    ctx.fillStyle = colors[idx % colors.length];
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.arc(cx, cy, radius, startAngle, startAngle + slice);
    ctx.closePath();
    ctx.fill();
    startAngle += slice;
  });

  // Cutout
  ctx.fillStyle = '#FFFFFF';
  ctx.beginPath();
  ctx.arc(cx, cy, innerRadius, 0, Math.PI * 2);
  ctx.fill();

  ctx.fillStyle = '#1E2923';
  ctx.font = 'bold 20px system-ui, -apple-system, sans-serif';
  ctx.textAlign = 'center';
  ctx.fillText(total, cx, cy + 4);
  ctx.fillStyle = '#6E7B74';
  ctx.font = '11px system-ui, sans-serif';
  ctx.fillText('total', cx, cy + 19);

  // Legend on right side
  const lx = width * 0.62;
  let ly = cy - (labels.length * 28) / 2 + 8;
  labels.forEach((label, idx) => {
    const v = values[idx] || 0;
    const pct = total > 0 ? Math.round((v / total) * 100) : 0;
    ctx.fillStyle = colors[idx % colors.length];
    ctx.fillRect(lx, ly - 10, 12, 12);
    ctx.fillStyle = '#1E2923';
    ctx.font = '600 12px system-ui, -apple-system, sans-serif';
    ctx.textAlign = 'left';
    ctx.fillText(label, lx + 20, ly);
    ctx.fillStyle = '#6E7B74';
    ctx.font = '11px system-ui, sans-serif';
    ctx.fillText(`${v} (${pct}%)`, lx + 20, ly + 15);
    ly += 34;
  });
}
