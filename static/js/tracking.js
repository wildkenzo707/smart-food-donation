// tracking.js — Leaflet.js + OpenStreetMap vehicle tracking with clearly labelled
// SIMULATED route playback and an automatic offline schematic fallback.

(function () {
  const data = window.TRACKING_DATA || { routePoints: [], deliveries: [] };
  const route = data.routePoints && data.routePoints.length ? data.routePoints : [
    { step: 0, lat: 12.9719, lng: 77.6412, label: 'Pickup Point (Demo)', progress_pct: 0 },
    { step: 1, lat: 12.9768, lng: 77.6348, label: 'Simulated Waypoint 1', progress_pct: 50 },
    { step: 2, lat: 12.9817, lng: 77.6285, label: 'NGO Drop-off (Demo)', progress_pct: 100 }
  ];

  let simIndex = 0;
  let simTimer = null;
  let map = null;
  let vehicleMarker = null;

  const coordsEl = document.getElementById('liveCoords');
  const statusEl = document.getElementById('gpsStatusLabel');
  const progressBar = document.getElementById('simProgressBar');
  const stepText = document.getElementById('simStepText');
  const btnStart = document.getElementById('btnStartSim');
  const btnStep = document.getElementById('btnStepSim');
  const btnReset = document.getElementById('btnResetSim');
  const mapEl = document.getElementById('vehicleMap');
  const fallbackWrap = document.getElementById('offlineMapFallback');
  const schematicCanvas = document.getElementById('schematicCanvas');

  function updateReadout(point) {
    if (coordsEl) coordsEl.textContent = `${point.lat.toFixed(5)}, ${point.lng.toFixed(5)}`;
    if (progressBar) progressBar.style.width = `${Math.max(8, point.progress_pct)}%`;
    if (stepText) stepText.textContent = `${point.label} (${point.progress_pct}% along simulated path)`;
    if (statusEl) {
      statusEl.textContent = point.progress_pct >= 100
        ? 'Simulated Route Completed'
        : point.progress_pct > 0
          ? 'Simulated In-Transit'
          : 'Simulated Dispatch Ready';
    }
  }

  function drawSchematic(activeIdx) {
    if (!schematicCanvas) return;
    const ctx = schematicCanvas.getContext('2d');
    const w = schematicCanvas.width;
    const h = schematicCanvas.height;
    ctx.clearRect(0, 0, w, h);

    // Background grid
    ctx.fillStyle = '#EEF4F0';
    ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = '#D6E2DA';
    ctx.lineWidth = 1;
    for (let x = 0; x < w; x += 50) {
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
    }
    for (let y = 0; y < h; y += 50) {
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
    }

    const lats = route.map((p) => p.lat);
    const lngs = route.map((p) => p.lng);
    const minLat = Math.min(...lats) - 0.004;
    const maxLat = Math.max(...lats) + 0.004;
    const minLng = Math.min(...lngs) - 0.004;
    const maxLng = Math.max(...lngs) + 0.004;

    const toX = (lng) => 60 + ((lng - minLng) / (maxLng - minLng || 1)) * (w - 120);
    const toY = (lat) => h - 55 - ((lat - minLat) / (maxLat - minLat || 1)) * (h - 110);

    // Dashed route polyline
    ctx.strokeStyle = '#1B4332';
    ctx.lineWidth = 3;
    ctx.setLineDash([7, 6]);
    ctx.beginPath();
    route.forEach((p, i) => {
      if (i === 0) ctx.moveTo(toX(p.lng), toY(p.lat));
      else ctx.lineTo(toX(p.lng), toY(p.lat));
    });
    ctx.stroke();
    ctx.setLineDash([]);

    // Start & end markers
    const start = route[0];
    const end = route[route.length - 1];
    ctx.fillStyle = '#1B4332';
    ctx.beginPath(); ctx.arc(toX(start.lng), toY(start.lat), 8, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#2D6A4F';
    ctx.beginPath(); ctx.arc(toX(end.lng), toY(end.lat), 8, 0, Math.PI * 2); ctx.fill();

    // Labels
    ctx.fillStyle = '#1E2923';
    ctx.font = 'bold 12px system-ui, sans-serif';
    ctx.fillText('Pickup (Demo)', toX(start.lng) - 36, toY(start.lat) + 24);
    ctx.fillText('NGO Drop-off (Demo)', toX(end.lng) - 52, toY(end.lat) - 16);

    // Vehicle marker
    const curr = route[activeIdx] || start;
    ctx.fillStyle = '#D96B27';
    ctx.beginPath(); ctx.arc(toX(curr.lng), toY(curr.lat), 11, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = '#FFFFFF'; ctx.lineWidth = 3; ctx.stroke();
  }

  function applyStep(idx) {
    simIndex = Math.max(0, Math.min(route.length - 1, idx));
    const pt = route[simIndex];
    updateReadout(pt);
    if (vehicleMarker && map) {
      vehicleMarker.setLatLng([pt.lat, pt.lng]).bindPopup(
        `<strong>Simulated Vehicle</strong><br>${pt.label}<br>${pt.lat.toFixed(5)}, ${pt.lng.toFixed(5)}`
      );
      map.panTo([pt.lat, pt.lng], { animate: true, duration: 0.4 });
    }
    drawSchematic(simIndex);
  }

  function showFallback() {
    if (fallbackWrap) fallbackWrap.style.display = 'block';
    if (mapEl) mapEl.style.display = 'none';
    drawSchematic(simIndex);
  }

  // Initialize Leaflet map if Leaflet loaded successfully
  if (typeof L !== 'undefined' && mapEl) {
    try {
      const start = route[0];
      const end = route[route.length - 1];
      map = L.map('vehicleMap').setView([start.lat, start.lng], 14);

      const tileLayer = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; OpenStreetMap contributors'
      });

      let tileErrors = 0;
      tileLayer.on('tileerror', () => {
        tileErrors += 1;
        if (tileErrors >= 2) showFallback();
      });
      tileLayer.addTo(map);

      const latlngs = route.map((p) => [p.lat, p.lng]);
      const polyline = L.polyline(latlngs, {
        color: '#1B4332',
        weight: 4,
        dashArray: '8 6'
      }).addTo(map);

      L.circleMarker([start.lat, start.lng], {
        radius: 8,
        fillColor: '#1B4332',
        color: '#FFFFFF',
        weight: 2,
        fillOpacity: 1
      }).addTo(map).bindPopup('<strong>Pickup Location (Demo)</strong>');

      L.circleMarker([end.lat, end.lng], {
        radius: 8,
        fillColor: '#2D6A4F',
        color: '#FFFFFF',
        weight: 2,
        fillOpacity: 1
      }).addTo(map).bindPopup('<strong>NGO Drop-off (Demo)</strong>');

      vehicleMarker = L.circleMarker([start.lat, start.lng], {
        radius: 10,
        fillColor: '#D96B27',
        color: '#FFFFFF',
        weight: 3,
        fillOpacity: 1
      }).addTo(map).bindPopup('<strong>Simulated Rescue Vehicle</strong>');

      map.fitBounds(polyline.getBounds(), { padding: [40, 40] });
    } catch (e) {
      showFallback();
    }
  } else {
    showFallback();
  }

  updateReadout(route[0]);

  if (btnStep) {
    btnStep.addEventListener('click', () => {
      if (simIndex < route.length - 1) applyStep(simIndex + 1);
      else applyStep(0);
    });
  }

  if (btnReset) {
    btnReset.addEventListener('click', () => {
      if (simTimer) {
        clearInterval(simTimer);
        simTimer = null;
        if (btnStart) btnStart.textContent = 'Play Simulated Route';
      }
      applyStep(0);
    });
  }

  if (btnStart) {
    btnStart.addEventListener('click', () => {
      if (simTimer) {
        clearInterval(simTimer);
        simTimer = null;
        btnStart.textContent = 'Play Simulated Route';
        return;
      }
      btnStart.textContent = 'Pause Simulation';
      simTimer = setInterval(() => {
        if (simIndex < route.length - 1) {
          applyStep(simIndex + 1);
        } else {
          clearInterval(simTimer);
          simTimer = null;
          btnStart.textContent = 'Play Simulated Route';
        }
      }, 1200);
    });
  }
})();
