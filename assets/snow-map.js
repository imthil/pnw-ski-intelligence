import { measure } from "./units.js?v=1";

const scales = {
  new: { index: 2, label: "New snow", levels: [0, 1, 5, 10, 20, 35],
         colors: ["#eff7f9", "#b9e2eb", "#72c3dc", "#329bc4", "#216491", "#293974"] },
  depth: { index: 3, label: "Snow depth", levels: [0, 1, 20, 50, 100, 200],
           colors: ["#f1f5fc", "#d5ddf8", "#b0bdec", "#838ed8", "#5b61b2", "#37296e"] },
};
const timeLabel = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/Los_Angeles", month: "short", day: "numeric",
  hour: "numeric", minute: "2-digit", timeZoneName: "short",
});
const stamp = value => timeLabel.format(new Date(value));
const byPanel = new WeakMap();
let snapshot;
let leaflet;

function loadSnapshot() {
  if (!snapshot) {
    snapshot = fetch("data/snow-maps.json", { cache: "no-cache" }).then(async response => {
      if (!response.ok) throw new Error("Missing map snapshot");
      const data = await response.json();
      if (data.schema !== 1) throw new Error("Unsupported snow map schema");
      return data.resorts;
    }).catch(error => {
      snapshot = null;
      throw error;
    });
  }
  return snapshot;
}

function loadAsset(tag, url, integrity) {
  const element = document.createElement(tag);
  element.integrity = integrity;
  element.crossOrigin = "anonymous";
  if (tag === "link") { element.rel = "stylesheet"; element.href = url; }
  else element.src = url;
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      element.remove();
      reject(new Error("Map library timed out"));
    }, 12000);
    element.onload = () => { clearTimeout(timer); resolve(); };
    element.onerror = () => {
      clearTimeout(timer);
      element.remove();
      reject(new Error("Map library unavailable"));
    };
    document.head.append(element);
  });
}

function loadLeaflet() {
  if (!leaflet) {
    const base = "https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet";
    leaflet = Promise.all([
      loadAsset("link", base + ".css", "sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY="),
      loadAsset("script", base + ".js", "sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo="),
    ]).then(() => window.L).catch(error => {
      leaflet = null;
      throw error;
    });
  }
  return leaflet;
}

function bucket(value, scale) {
  for (let i = scale.levels.length - 1; i >= 0; i--) {
    if (value >= scale.levels[i]) return scale.colors[i];
  }
  return scale.colors[0];
}

function drawLegend(list, scale) {
  list.replaceChildren(...scale.levels.map((lower, index) => {
    const next = scale.levels[index + 1];
    const item = document.createElement("li");
    const sample = document.createElement("span");
    sample.className = "snow-map-swatch";
    sample.style.backgroundColor = scale.colors[index];
    sample.setAttribute("aria-hidden", "true");
    item.append(sample);
    item.insertAdjacentHTML("beforeend", measure("snow", lower, { max: next == null ? undefined : next - 1, plus: next == null }));
    return item;
  }));
  const missing = document.createElement("li");
  missing.textContent = "Unshaded: no data";
  list.append(missing);
}

function renderLayer(panel, map, overlays, L, data, key) {
  const scale = scales[key];
  const [dy, dx] = data.half;
  const status = panel.querySelector(".snow-map-status");
  const legend = panel.querySelector(".snow-map-legend");
  const center = data.cells.find(([lat, lon]) => Math.abs(lat - data.center[0]) < 0.00001
                                       && Math.abs(lon - data.center[1]) < 0.00001);
  const atResort = center?.[scale.index];
  const validity = key === "new" ? `${stamp(data.from)} to ${stamp(data.to)}` : `as of ${stamp(data.from)}`;
  const expired = data.retained || Date.parse(data.to) <= Date.now();
  status.innerHTML = `${expired ? "Stale map · " : ""}${scale.label} ${validity}. ${Number.isFinite(atResort) ? `${measure("snow", atResort)} at the resort point.` : "Resort point unavailable."}`;
  status.classList.toggle("snow-map-stale", expired);
  overlays.clearLayers();
  map.closePopup();
  for (const cell of data.cells) {
    const [lat, lon] = cell;
    const value = cell[scale.index];
    if (!Number.isFinite(value)) continue;
    L.rectangle([[lat - dy, lon - dx], [lat + dy, lon + dx]], {
      color: "#3e697e", weight: .6, opacity: .65, fillColor: bucket(value, scale), fillOpacity: .61,
    }).bindPopup(() => `${scale.label}: ${measure("snow", value)}`).addTo(overlays);
  }
  drawLegend(legend, scale);
}

async function createMap(panel, data) {
  const L = await loadLeaflet();
  if (!L) throw new Error("Map library missing");
  const canvas = panel.querySelector(".snow-map-canvas");
  const missingBase = panel.querySelector(".snow-map-base-note");
  canvas.hidden = false;
  const map = L.map(canvas, { maxZoom: 13, minZoom: 7, scrollWheelZoom: false, maxBoundsViscosity: .75 });
  const [dy, dx] = data.half;
  const bounds = L.latLngBounds(data.cells.map(cell => cell.slice(0, 2)));
  const extent = L.latLngBounds([bounds.getSouth() - dy, bounds.getWest() - dx],
                               [bounds.getNorth() + dy, bounds.getEast() + dx]);
  map.fitBounds(extent, { padding: [8, 8], maxZoom: 12 }).setMaxBounds(extent.pad(.7));
  let tileLoaded = false;
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 13, keepBuffer: 1,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
  }).on("tileload", () => { tileLoaded = true; missingBase.hidden = true; })
    .on("tileerror", () => { if (!tileLoaded) missingBase.hidden = false; })
    .addTo(map);
  const overlays = L.layerGroup().addTo(map);
  L.circleMarker(data.center, { radius: 5, color: "#173b48", weight: 2, fillColor: "white",
    fillOpacity: 1, interactive: false, pane: "markerPane" }).addTo(map);
  const controls = panel.querySelector(".snow-map-controls");
  const buttons = controls.querySelectorAll("button");
  for (const button of buttons) {
    button.addEventListener("click", () => {
      for (const other of buttons) other.setAttribute("aria-pressed", String(other === button));
      renderLayer(panel, map, overlays, L, data, button.dataset.snowLayer);
    });
  }
  const method = panel.querySelector(".snow-map-method");
  const source = document.createElement("a");
  source.href = "https://open-meteo.com/en/docs";
  source.textContent = "Open-Meteo";
  const license = document.createElement("a");
  license.href = "https://creativecommons.org/licenses/by/4.0/";
  license.textContent = "CC BY 4.0";
  method.prepend(data.model + ` · ~${data.spacing_km} km samples via `, source, " (", license, "). ");
  renderLayer(panel, map, overlays, L, data, "new");
  controls.hidden = false;
  method.hidden = false;
  panel.querySelector(".snow-map-legend").hidden = false;
  return map;
}

export async function showSnowMap(panel) {
  if (!byPanel.has(panel)) {
    const open = loadSnapshot().then(resorts => {
      const data = resorts[panel.dataset.snowResort];
      if (!data?.cells?.length) throw new Error("Snow snapshot unavailable");
      return createMap(panel, data);
    }).catch(error => {
      byPanel.delete(panel);
      throw error;
    });
    byPanel.set(panel, open);
  }
  const map = await byPanel.get(panel);
  requestAnimationFrame(() => { if (panel.offsetWidth) map.invalidateSize({ pan: false }); });
}
