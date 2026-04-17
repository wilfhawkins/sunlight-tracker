// Seattle Sunny Patios frontend

const SEATTLE = [47.6062, -122.3321];

const map = L.map("map").setView(SEATTLE, 14);
L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: "© OpenStreetMap",
}).addTo(map);

const markers = L.layerGroup().addTo(map);
const whenInput = document.getElementById("when");
const sunnyOnly = document.getElementById("sunny-only");
const listEl = document.getElementById("list");
const metaEl = document.getElementById("meta");

let userLoc = null;
let lastVenues = [];
let lastCenter = { lat: SEATTLE[0], lng: SEATTLE[1] };

restoreFromUrl();
if (!whenInput.value) whenInput.value = localIsoNow();

document.getElementById("now").addEventListener("click", () => {
  whenInput.value = localIsoNow();
  load();
});
document.getElementById("refresh").addEventListener("click", load);
document.getElementById("locate").addEventListener("click", geolocate);
sunnyOnly.addEventListener("change", () => { saveToUrl(); render(); });
whenInput.addEventListener("change", () => { saveToUrl(); load(); });

map.on("moveend", () => {
  // optional: re-search after a meaningful pan
  const c = map.getCenter();
  const moved = haversine(c.lat, c.lng, lastCenter.lat, lastCenter.lng);
  if (moved > 1500) {
    lastCenter = { lat: c.lat, lng: c.lng };
    saveToUrl();
    load();
  }
});

function localIsoNow() {
  const d = new Date();
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 16);
}

function saveToUrl() {
  const params = new URLSearchParams();
  if (whenInput.value) params.set("when", whenInput.value);
  if (sunnyOnly.checked) params.set("sunny", "1");
  params.set("lat", lastCenter.lat.toFixed(5));
  params.set("lng", lastCenter.lng.toFixed(5));
  history.replaceState(null, "", "?" + params.toString());
}

function restoreFromUrl() {
  const p = new URLSearchParams(location.search);
  if (p.get("when")) whenInput.value = p.get("when");
  if (p.get("sunny") === "1") sunnyOnly.checked = true;
  const lat = parseFloat(p.get("lat"));
  const lng = parseFloat(p.get("lng"));
  if (Number.isFinite(lat) && Number.isFinite(lng)) {
    lastCenter = { lat, lng };
    map.setView([lat, lng], 14);
  }
}

function geolocate() {
  if (!navigator.geolocation) {
    alert("Geolocation not supported");
    return;
  }
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      userLoc = { lat: pos.coords.latitude, lng: pos.coords.longitude };
      lastCenter = userLoc;
      map.setView([userLoc.lat, userLoc.lng], 15);
      L.circleMarker([userLoc.lat, userLoc.lng], {
        radius: 6, color: "#fff", fillColor: "#3da9fc", fillOpacity: 1,
      }).addTo(markers).bindPopup("You");
      saveToUrl();
      load();
    },
    (err) => alert("Geolocation failed: " + err.message),
    { enableHighAccuracy: true, timeout: 10000 }
  );
}

async function load() {
  listEl.innerHTML = '<p class="muted">Loading…</p>';
  metaEl.textContent = "";
  markers.clearLayers();

  const whenLocal = whenInput.value;
  const whenIso = whenLocal ? new Date(whenLocal).toISOString() : "";
  const params = new URLSearchParams();
  if (whenIso) params.set("when", whenIso);
  params.set("lat", lastCenter.lat);
  params.set("lng", lastCenter.lng);

  try {
    const resp = await fetch(`/api/venues?${params}`);
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    lastVenues = data.venues || [];
    if (data.cloud_cover_pct != null) {
      metaEl.textContent = `☁ ${Math.round(data.cloud_cover_pct)}% cloud · ${data.count} venues`;
    } else {
      metaEl.textContent = `${data.count} venues`;
    }
    if (data.demo_mode) {
      metaEl.textContent += " · ⚠ demo data (set GOOGLE_PLACES_API_KEY)";
    }
    render();
  } catch (err) {
    listEl.innerHTML = `<p class="muted">Failed to load: ${err.message}</p>`;
  }
}

function render() {
  markers.clearLayers();
  if (userLoc) {
    L.circleMarker([userLoc.lat, userLoc.lng], {
      radius: 6, color: "#fff", fillColor: "#3da9fc", fillOpacity: 1,
    }).addTo(markers).bindPopup("You");
  }

  const filtered = sunnyOnly.checked
    ? lastVenues.filter((v) => v.sun.in_sun)
    : lastVenues;

  if (filtered.length === 0) {
    listEl.innerHTML = '<p class="muted">No venues match.</p>';
    return;
  }

  listEl.innerHTML = "";
  for (const v of filtered) {
    const score = v.sun.score;
    const color = scoreToColor(score);
    const marker = L.circleMarker([v.lat, v.lng], {
      radius: 8, color: "#000", weight: 1, fillColor: color, fillOpacity: 0.95,
    }).bindPopup(popupHtml(v));
    marker.addTo(markers);

    const card = document.createElement("div");
    card.className = "venue";
    card.dataset.id = v.id;
    card.innerHTML = `
      <h3>
        <span>${escapeHtml(v.name || "Unnamed")}</span>
        ${badgeFor(v.sun)}
      </h3>
      <div class="muted">${escapeHtml(v.address || "")}</div>
      <div class="muted">
        ${v.rating ? `★ ${v.rating} (${v.rating_count || 0})` : ""}
        ${v.maps_url ? `· <a href="${v.maps_url}" target="_blank" rel="noopener">Maps</a>` : ""}
        ${distanceLabel(v)}
      </div>
      <div class="timeline" data-pending="1"></div>
    `;
    card.addEventListener("click", () => {
      map.setView([v.lat, v.lng], 17);
      marker.openPopup();
      const tl = card.querySelector(".timeline");
      if (tl && tl.dataset.pending === "1") {
        tl.dataset.pending = "0";
        loadTimeline(card, v);
      }
    });
    listEl.appendChild(card);
  }
}

function badgeFor(sun) {
  if (!sun.is_up) return '<span class="badge">night</span>';
  if (!sun.in_sun) return '<span class="badge">shaded</span>';
  if (sun.score >= 0.7) return '<span class="badge sun">☀ sunny</span>';
  return '<span class="badge partial">⛅ partial</span>';
}

function distanceLabel(v) {
  if (!userLoc) return "";
  const m = haversine(userLoc.lat, userLoc.lng, v.lat, v.lng);
  const min = Math.round(m / 1.3 / 60);
  return ` · ${formatDist(m)} (${min} min walk)`;
}

function formatDist(m) {
  return m < 1000 ? `${Math.round(m)} m` : `${(m / 1000).toFixed(1)} km`;
}

function haversine(lat1, lng1, lat2, lng2) {
  const r = 6371000;
  const toRad = (x) => (x * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLng = toRad(lng2 - lng1);
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLng / 2) ** 2;
  return 2 * r * Math.asin(Math.min(1, Math.sqrt(a)));
}

function scoreToColor(score) {
  if (score <= 0) return "#4a5560";
  if (score >= 0.7) return "#f5c518";
  return "#d9a86b";
}

async function loadTimeline(card, v) {
  const startIso = whenInput.value
    ? new Date(whenInput.value).toISOString()
    : new Date().toISOString();
  const url = `/api/venues/${encodeURIComponent(v.id)}/timeline?lat=${v.lat}&lng=${v.lng}&hours=3&step_minutes=20&start=${encodeURIComponent(startIso)}`;
  try {
    const resp = await fetch(url);
    if (!resp.ok) return;
    const data = await resp.json();
    const tl = card.querySelector(".timeline");
    tl.innerHTML = "";
    for (const p of data.points) {
      const d = document.createElement("div");
      d.style.background = scoreToColor(p.score);
      d.title = `${new Date(p.t).toLocaleTimeString()} · score ${p.score}`;
      tl.appendChild(d);
    }
  } catch {
    /* noop */
  }
}

function popupHtml(v) {
  return `
    <strong>${escapeHtml(v.name || "")}</strong><br>
    ${escapeHtml(v.address || "")}<br>
    Sun ${v.sun.altitude_deg}° alt / ${v.sun.azimuth_deg}° az<br>
    Score: <strong>${v.sun.score}</strong>
    ${v.sun.cloud_cover_pct != null ? `· ☁ ${Math.round(v.sun.cloud_cover_pct)}%` : ""}
  `;
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

load();
