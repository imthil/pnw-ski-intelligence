import { measure, mountUnitControls } from "./units.js?v=1";
import { hourlyFreshness, loadDashboard, loadSource } from "./dashboard-data.js?v=1";

mountUnitControls(document);

const resorts = {
  crystal: { name: "Crystal Mountain", region: "Washington", elevation: 1701, agency: "NWS point forecast", point: ["46.9354", "-121.4741"] },
  stevens: { name: "Stevens Pass", region: "Washington", elevation: 1500, agency: "NWS point forecast", point: ["47.7448", "-121.0890"] },
  whistler: { name: "Whistler Blackcomb", region: "British Columbia", elevation: 1850, agency: "Environment Canada · village", point: ["50.0714", "-122.9572"] },
};
const tz = "America/Los_Angeles";
const pacificStamp = new Intl.DateTimeFormat("en-US", {
  timeZone: tz, month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short",
});
const pacificDay = new Intl.DateTimeFormat("en-US", {
  timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit",
});
const dayLabel = new Intl.DateTimeFormat("en-US", {
  timeZone: "UTC", weekday: "short", month: "short", day: "numeric",
});
const weekdayLabel = new Intl.DateTimeFormat("en-US", { timeZone: "UTC", weekday: "short" });

const escapeHTML = value => String(value ?? "").replace(/[&<>"']/g, char => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[char]));
const formatDay = day => dayLabel.format(new Date(day + "T12:00:00Z"));
const stamp = value => pacificStamp.format(new Date(value));
function today() {
  const parts = Object.fromEntries(pacificDay.formatToParts(new Date()).map(part => [part.type, part.value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
}
const age = value => (Date.now() - Date.parse(value)) / 3.6e6;
const expired = (source, field, hours) => !source || source.retained || !(age(source[field]) <= hours);
const range = value => value ? measure("snow", value[0], { max: value[1] }) : "—";
const percent = value => Math.round(100 * value.hits / value.members);
const odds = value => value
  ? `${percent(value)}% <small>${escapeHTML(value.hits)}/${escapeHTML(value.members)}</small>`
  : "—";

// Compare the displayed whole percentage so the badge and legend agree at cutoffs.
function dayStatus(value, stale) {
  if (stale) return { key: "neutral", label: "Stale", mark: "?" };
  if (!value) return { key: "neutral", label: "Unavailable", mark: "?" };
  const chance = percent(value);
  if (chance >= 60) return { key: "good", label: "Good", mark: "✓" };
  if (chance >= 30) return { key: "mixed", label: "Mixed", mark: "–" };
  return { key: "low", label: "Low", mark: "!" };
}

function dayBadge(value, stale) {
  const status = dayStatus(value, stale);
  return `<span class="day-badge day-${status.key}"><span aria-hidden="true">${status.mark}</span> ${status.label}${value ? ` <span>${percent(value)}%</span>` : ""}</span>`;
}

function bestDay(days) {
  let best = null;
  for (const day of days) {
    if (day.favorable && (!best || percent(day.favorable) > percent(best.favorable))) best = day;
  }
  return best;
}

const spotlight = document.querySelector("#spotlight");
const spotlightBody = document.querySelector("#spotlight-body");
const featuredButtons = [...spotlight.querySelectorAll("[data-featured-resort]")];
let featuredResort = "whistler";
let spotlightData;
let stormWatchData;

function upcomingDays(ensemble) {
  const first = today();
  return ensemble?.days.filter(day => day.date >= first) || [];
}

function snowTrendReading(day) {
  return `<time datetime="${day.date}">${formatDay(day.date)}</time>
    <strong>${day.snow_cm ? range(day.snow_cm) : "Unavailable"}</strong>`;
}

function drawSnowTrend(days, upper) {
  if (!days.some(day => day.snow_cm)) return "";
  const items = days.map((day, i) => {
    const [low, high] = day.snow_cm || [];
    const bar = high > 0
      ? `<span class="trend-bar" style="--bar-height:${high / upper * 100}%;--low-share:${low / high * 100}%"></span>`
      : Number.isFinite(high) ? '<span class="trend-zero"></span>' : '<span class="trend-missing">—</span>';
    return `<li><button type="button" class="trend-day" data-trend-index="${i}" aria-pressed="${i === 0}">
      <span class="trend-track" aria-hidden="true">${bar}</span>
      <span class="trend-label" aria-hidden="true">${weekdayLabel.format(new Date(day.date + "T12:00:00Z"))}</span>
      <span class="sr-only">${formatDay(day.date)}, ${day.snow_cm ? range(day.snow_cm) : "Unavailable"}</span>
    </button></li>`;
  }).join("");
  return `<section class="snow-trend" aria-labelledby="snow-trend-title">
    <div class="trend-heading"><h3 id="snow-trend-title">Snow by day</h3><span>${measure("snow", 0, { max: upper })} scale</span></div>
    <p class="trend-readout">${snowTrendReading(days[0])}</p>
    <ol role="list" aria-label="Daily snowfall ranges">${items}</ol>
    <p class="trend-note">Dark fill reaches the low estimate. The full bar reaches the high estimate.</p>
  </section>`;
}

function showSpotlight() {
  showStormWatch();
  if (!spotlightData) return;
  const { name } = resorts[featuredResort];
  const ensemble = spotlightData.resorts[featuredResort]?.ensemble;
  const days = upcomingDays(ensemble);
  const first = days[0];
  const stale = expired(ensemble, "fetched_at", hourlyFreshness);
  const highest = Math.max(1, ...Object.values(spotlightData.resorts)
    .flatMap(resort => upcomingDays(resort.ensemble).map(day => day.snow_cm?.[1] || 0)));
  const upper = Math.ceil(highest / 5) * 5;
  const target = `forecast-${featuredResort}`;
  spotlight.dataset.resort = featuredResort;
  for (const button of featuredButtons) {
    button.setAttribute("aria-pressed", String(button.dataset.featuredResort === featuredResort));
  }
  spotlightBody.innerHTML = `<div class="spotlight-reading">
    <div class="spotlight-title"><h2>${name}</h2>${first ? `<span>${formatDay(first.date)}</span>` : ""}</div>
    ${first ? `<dl class="spotlight-snow">
      <dt>Snow by 8 a.m.</dt><dd>${range(first.snow_cm)}</dd>
    </dl>
    <dl class="spotlight-stats">
      <div><dt>Ski-weather odds</dt><dd>${dayBadge(first.favorable, stale)}</dd></div>
      <div><dt>Daytime high</dt><dd>${measure("temperature", first.daytime_high_c)}</dd></div>
      <div><dt>Peak wind</dt><dd>${measure("wind", first.daytime_peak_wind_kmh)}</dd></div>
    </dl>` : "<p>Forecast data is unavailable for this resort.</p>"}
    <a class="spotlight-link" href="#${target}" data-forecast="${target}">Full forecast</a>
  </div>${drawSnowTrend(days, upper)}`;

  const chart = spotlightBody.querySelector(".snow-trend");
  chart?.addEventListener("click", event => {
    const button = event.target.closest("[data-trend-index]");
    if (!button || button.getAttribute("aria-pressed") === "true") return;
    chart.querySelector('[data-trend-index][aria-pressed="true"]').setAttribute("aria-pressed", "false");
    button.setAttribute("aria-pressed", "true");
    chart.querySelector(".trend-readout").innerHTML = snowTrendReading(days[Number(button.dataset.trendIndex)]);
  });
}

for (const button of featuredButtons) {
  button.addEventListener("click", () => {
    featuredResort = button.dataset.featuredResort;
    showSpotlight();
  });
}

function dailyOverview(days, name, stale) {
  const rows = days.map(d => `<tr>
    <th scope="row">${formatDay(d.date)}</th><td>${range(d.snow_cm)}</td>
    <td>${dayBadge(d.favorable, stale)}</td></tr>`).join("");
  return `<table class="daily-overview" aria-label="Daily forecast for ${escapeHTML(name)}">
    <thead><tr><th scope="col">Day</th><th scope="col">Snow by 8 a.m.</th><th scope="col">Ski-weather odds</th></tr></thead>
    <tbody>${rows}</tbody></table>`;
}

function weatherDetails(days, name, notes = "") {
  const rows = days.map(d => `<tr>
    <th scope="row">${formatDay(d.date)}</th><td>${odds(d.powder)}</td><td>${odds(d.favorable)}</td>
    <td>${measure("temperature", d.daytime_high_c)}</td>
    <td>${measure("wind", d.daytime_peak_wind_kmh)}</td>
    <td>${measure("altitude", d.freezing_m)}</td></tr>`).join("");
  return `<details class="model-details">
    <summary>Weather and model details</summary>
    ${notes}
    <p class="table-hint">Scroll across for wind and freezing level.</p>
    <div class="table-scroll" tabindex="0" role="region" aria-label="Detailed forecast for ${escapeHTML(name)}">
      <table class="daily-table"><thead><tr><th scope="col">Day</th>
        <th scope="col">Powder odds</th><th scope="col">Favorable odds</th><th scope="col">High</th>
        <th scope="col">Peak wind</th><th scope="col">Freezing level</th></tr></thead><tbody>${rows}</tbody></table>
    </div>
  </details>`;
}

function officialForecast(agency, source) {
  if (!source) return `<p class="provenance">${agency} · Unavailable</p>`;
  const stale = expired(source, "issued_at", 24) || Date.parse(source.valid_until) < Date.now();
  return `<details class="official-forecast">
    <summary>${agency} ${stale ? '<b class="flag">Stale</b>' : ""}</summary>
    <p class="provenance">Issued ${stamp(source.issued_at)} · Agency units</p>
    <p><strong>${escapeHTML(source.period)}</strong> · ${escapeHTML(source.text)}</p></details>`;
}

function windyLink(name, [lat, lon]) {
  const url = `https://www.windy.com/multimodel/${lat}/${lon}?${lat},${lon},10`;
  return `<a class="windy-link" href="${url}" target="_blank" rel="noopener noreferrer"
    aria-label="Compare models on Windy.com for ${name} (opens in a new tab)">Compare models on Windy.com</a>`;
}

function snowMapPanel(key, name, [lat, lon]) {
  const windy = `https://www.windy.com/?`;
  return `<details class="snow-map-panel" data-snow-resort="${key}">
    <summary>Snow map</summary>
    <div role="group" class="snow-map-controls" aria-label="Snow layer" hidden>
      <button type="button" data-snow-layer="new" aria-pressed="true">New snow</button>
      <button type="button" data-snow-layer="depth" aria-pressed="false">Snow depth</button>
    </div>
    <p class="snow-map-status" role="status">Loading snow map…</p>
    <div class="snow-map-canvas" role="region" aria-label="Snow map around ${name}" hidden></div>
    <ul class="snow-map-legend" aria-label="Snow scale" hidden></ul>
    <p class="snow-map-base-note provenance" hidden>Basemap unavailable. The shaded cells show the forecast grid.</p>
    <p class="snow-map-method provenance" hidden>Model estimates at kilometer scale. Select a cell for its estimate. The white dot marks the resort forecast point.</p>
    <div class="snow-map-links">
      <a href="${windy}snowAccu,${lat},${lon},10" target="_blank" rel="noopener noreferrer">New snow on Windy.com</a>
      <a href="${windy}snowcover,${lat},${lon},10" target="_blank" rel="noopener noreferrer">Snow depth on Windy.com</a>
    </div>
  </details>`;
}

function openSnowMap(panel) {
  import("./snow-map.js?v=3")
    .then(module => module.showSnowMap(panel))
    .catch(() => {
      panel.querySelector(".snow-map-status").textContent = "Snow map unavailable. The Windy links open the corresponding layers.";
    });
}

document.addEventListener("toggle", event => {
  const panel = event.target;
  if (panel.open && panel.matches(".snow-map-panel")) openSnowMap(panel);
}, true);

function mountainCards(key, data) {
  const { name, region, elevation, agency, point } = resorts[key];
  const { ensemble, official } = data;
  const days = upcomingDays(ensemble);
  const available = Boolean(days.length);
  const stale = expired(ensemble, "fetched_at", hourlyFreshness);
  const storm = ensemble?.storm;
  const stormText = storm && Date.parse(storm.end) > Date.now()
    ? `${stamp(storm.start)} to ${stamp(storm.end)} · ${range(storm.snow_cm)}`
    : "No upcoming window in this snapshot.";
  const best = stale ? null : bestDay(days);
  const flag = stale || !available ? `<span class="flag">${available ? "Stale" : "Unavailable"}</span>` : "";
  const target = `forecast-${key}`;
  const modelNotes = `<p class="provenance">Forecast elevation ${measure("altitude", elevation)} · GEFS retrieved ${ensemble ? stamp(ensemble.fetched_at) : "unavailable"}</p>
    <p class="storm"><strong>Strongest 12-hour snow window</strong> ${stormText}</p>`;
  const summary = `<article class="resort-card">
    <div class="resort-heading"><div><p class="location">${region}</p><h3>${name}</h3></div>${flag}</div>
    <dl class="resort-metric"><dt>7-day snowfall forecast</dt><dd>${available ? range(ensemble.snow_cm) : "—"}</dd></dl>
    ${best ? `<p class="best-day"><span>Best chance · ${formatDay(best.date)}</span> ${dayBadge(best.favorable, false)}</p>` : ""}
    <div class="card-depth" data-depth="${key}"></div>
    <a class="card-link" href="#${target}" data-forecast="${target}" aria-label="View daily forecast for ${name}">View daily forecast</a>
  </article>`;
  const detail = `<section class="forecast-panel" id="${target}" aria-labelledby="${target}-title" tabindex="-1" hidden>
    <div class="forecast-panel-head">
      <h3 id="${target}-title">${name} <span>daily forecast</span></h3>
      <button type="button" data-close-forecast aria-label="Close daily forecast for ${name}">Close</button>
    </div>
    <div class="forecast-content">
      ${flag ? `<p class="forecast-warning">${flag}</p>` : ""}
      ${available ? dailyOverview(days, name, stale) + weatherDetails(days, name, modelNotes)
        : "<p>No usable ensemble guidance for upcoming dates.</p>"}
      ${snowMapPanel(key, name, point)}
      ${officialForecast(agency, official)}
      ${windyLink(name, point)}
    </div>
  </section>`;
  return { summary, detail };
}

function showWeekend(data) {
  const { weekend_dates: dates, weekend_leaders: leaders, note } = data;
  const verdict = document.querySelector("#weekend-verdict");
  const help = document.querySelector("#weekend-help");
  const comparison = document.querySelector("#weekend-call");
  if (!dates?.length || dates[0] < today()) {
    verdict.textContent = "Waiting for a current weekend snapshot.";
    verdict.classList.remove("has-leader");
    help.textContent = "";
    comparison.innerHTML = "";
    return;
  }
  document.querySelector("#weekend-dates").textContent = dates.map(formatDay).join(" + ");
  const rows = Object.entries(resorts).map(([key, resort]) => {
    const source = data.resorts[key]?.ensemble;
    const eligible = !expired(source, "fetched_at", hourlyFreshness) && source.weekend?.dates.join() === dates.join();
    return { key, name: resort.name, stats: eligible ? source.weekend : null };
  });
  const complete = leaders.length && rows.every(row => row.stats);
  const heading = complete
    ? `${leaders.map(key => resorts[key].name).join(", ")} ${leaders.length > 1 ? "tie for the lead" : "leads"}`
    : "Comparison unavailable";
  verdict.textContent = heading;
  verdict.classList.toggle("has-leader", Boolean(complete));
  const leadingOdds = complete ? rows.find(row => row.key === leaders[0])?.stats.favorable : null;
  help.textContent = leadingOdds
    ? `${percent(leadingOdds)}% chance of favorable ski weather on at least one day.` : "";
  comparison.innerHTML = `<details class="weekend-comparison"><summary>Compare all three resorts</summary>
    <table class="weekend-table" aria-label="Weekend ski weather odds">
    <thead><tr><th scope="col">Resort</th><th scope="col">Favorable</th><th scope="col">Powder</th></tr></thead>
    <tbody>${rows.map(row => `<tr class="${complete && leaders.includes(row.key) ? "is-leader" : ""}"><th scope="row">${row.name}</th>
      <td>${odds(row.stats?.favorable)}</td><td>${odds(row.stats?.powder)}</td></tr>`).join("")}</tbody></table>
    ${complete && note?.kind === "gemini" ? `<p class="provenance">Gemini summary · ${escapeHTML(note.text)}</p>` : ""}
    </details>`;
}

function openForecast(target, scroll = false) {
  const panels = document.querySelector("#forecast-details");
  const panel = /^forecast-(crystal|stevens|whistler)$/.test(target) ? document.getElementById(target) : null;
  panels.hidden = !panel;
  for (const item of panels.children) item.hidden = item !== panel;
  const resort = panel?.id.slice("forecast-".length);
  if (resort && resort !== featuredResort) {
    featuredResort = resort;
    showSpotlight();
  }
  if (panel && scroll) panel.scrollIntoView();
  const snow = panel?.querySelector(".snow-map-panel[open]");
  if (snow) openSnowMap(snow);
}

const openForecastLink = event => {
  const link = event.target.closest("[data-forecast]");
  if (link) openForecast(link.dataset.forecast);
};
document.querySelector("#resort-grid").addEventListener("click", openForecastLink);
spotlightBody.addEventListener("click", openForecastLink);
window.addEventListener("hashchange", () => openForecast(location.hash.slice(1), true));
document.querySelector("#forecast-details").addEventListener("click", event => {
  const button = event.target.closest("[data-close-forecast]");
  if (!button) return;
  const target = button.closest(".forecast-panel").id;
  const link = document.querySelector(`[data-forecast="${target}"]`);
  history.replaceState(null, "", "#outlook");
  openForecast("");
  link?.focus();
});

function showSourceStatus(batch, data, failed) {
  const pulse = document.querySelector(".source-status .pulse");
  const label = document.querySelector("#freshness");
  const panel = document.querySelector("#source-status-panel");
  const checkedAt = batch?.checked_at ?? data.attempted_at;
  const checkTime = checkedAt ? stamp(checkedAt) : "";
  const checkLabel = checkTime ? ` · ${checkTime}` : "";
  const checkDetail = checkTime ? `<p>Last checked <time datetime="${escapeHTML(checkedAt)}">${checkTime}</time></p>` : "";
  pulse.hidden = false;
  if (!batch) {
    const current = Object.values(data.resorts).filter(r => !expired(r.ensemble, "fetched_at", hourlyFreshness)).length;
    label.textContent = current === 3
      ? `Forecast current${checkLabel}`
      : `${failed ? "Forecast unavailable" : current ? "Partial forecast coverage" : "No current forecast"}${checkLabel}`;
    pulse.classList.toggle("stale", current < 3);
    panel.innerHTML = `<h2>Source coverage</h2>${checkDetail}<p>Coverage details are unavailable for this update.</p>`;
    return;
  }
  const rows = batch.health.map(({ name, current, total }) => `<div><dt>${escapeHTML(name)}</dt>
    <dd class="${current < total ? "source-limited" : ""}">${current} of ${total} current</dd></div>`).join("");
  const releases = batch.model_releases.map(({ name, run_at }) => `<div><dt>${escapeHTML(name)}</dt>
    <dd>${run_at ? `<time datetime="${escapeHTML(run_at)}">${stamp(run_at)}</time>` : "Time unavailable"}</dd></div>`).join("");
  panel.innerHTML = `<h2>Source coverage at last check</h2>${checkDetail}<dl>${rows}</dl>
    <p>Each source keeps its own report time.</p>
    <details><summary>Latest model cycles</summary><dl>${releases}</dl>
    <p>Open-Meteo reports these cycle times. A forecast may pick up a new cycle on a later check.</p></details>`;
  const stale = expired(batch, "checked_at", hourlyFreshness);
  const limited = batch.health.some(({ current, total }) => current < total);
  const message = stale ? "Last source check" : limited ? "Some sources limited" : "Sources checked";
  label.textContent = `${message}${checkLabel}`;
  pulse.classList.toggle("stale", stale || limited);
}

function render(data, failed, batch) {
  spotlightData = data;
  const cards = Object.keys(resorts).map(key => mountainCards(key, data.resorts[key] || {}));
  document.querySelector("#resort-grid").innerHTML = cards.map(card => card.summary).join("");
  document.querySelector("#forecast-details").innerHTML = cards.map(card => card.detail).join("");
  showSourceStatus(batch, data, failed);
  showWeekend(data);
  openForecast(location.hash.slice(1), true);
  showSpotlight();
}

async function boot() {
  const batch = await loadDashboard();
  let data;
  try {
    data = await loadSource("forecast.json", 2);
  } catch { /* Forecasts can be unavailable while observations still load. */ }
  render(data || { resorts: {}, weekend_leaders: [] }, !data, batch);
  showDepth();
}
boot();

const compass = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
const stormHours = new Intl.DateTimeFormat("en-US", { timeZone: tz, weekday: "short", hour: "numeric" });
const stormGrades = {
  good: ["good", "✓", "Good for fresh snow"], mixed: ["mixed", "–", "Mixed for fresh snow"],
  poor: ["low", "!", "Poor for fresh snow"], unavailable: ["neutral", "?", "Outlook unavailable"],
};

function buoyTiming(timing) {
  const hours = Math.abs(timing.offset_h);
  if (hours <= 2) return "Near forecast timing";
  return `About ${hours}h ${timing.offset_h < 0 ? "earlier" : "later"} than forecast`;
}

function buoyDetail(buoy) {
  const link = `https://www.ndbc.noaa.gov/station_realtime.php?station=${encodeURIComponent(buoy.id)}`;
  const name = `<a href="${link}">${escapeHTML(buoy.name)}</a>`;
  const measured = buoy.at ? ` · ${stamp(buoy.at)}` : "";
  const pressure = Number.isFinite(buoy.pressure_hpa) ? `${buoy.pressure_hpa} hPa` : "";
  const delta = Number.isFinite(buoy.pressure_change_hpa) ? ` (${buoy.pressure_change_hpa > 0 ? "+" : ""}${buoy.pressure_change_hpa} over 3h)` : "";
  const direction = Number.isFinite(buoy.wind_from_deg) ? `${compass[Math.round(buoy.wind_from_deg / 45) % 8]} ` : "";
  const wind = Number.isFinite(buoy.wind_kmh) ? `${direction}${measure("wind", buoy.wind_kmh)}` : "";
  const timing = buoy.timing ? `<p>${buoyTiming(buoy.timing)} · Observed ${stamp(buoy.timing.observed_at)}.</p>` : "";
  return `<div><p>${name}${measured}</p>${buoy.fresh && !expired(buoy, "at", 3)
    ? `<p>${[pressure + delta, wind].filter(Boolean).join(" · ")}</p>${timing}` : "<p>Recent readings unavailable.</p>"}</div>`;
}

function stormReason(reason, cm) {
  const amount = measure("snow", cm, { precise: true });
  switch (reason) {
    case "cold_snow": return `About ${amount} of fresh snow is forecast. It should stay cold enough for snow at this elevation.`;
    case "near_freezing": return `About ${amount} of snow is forecast. Warmer periods could limit how much sticks at this elevation.`;
    case "missing_freezing": return `About ${amount} of snow is forecast. The freezing level is unavailable.`;
    case "modest_snow": return `Expect a modest amount of fresh snow, about ${amount}.`;
    case "little_snow": return "The storm is forecast to bring little fresh snow at this elevation.";
    case "quiet": return "No substantial storm window is forecast in the next two days.";
    default: return "A current fresh-snow outlook is unavailable.";
  }
}

function showStormWatch() {
  if (stormWatchData === undefined) return;
  const rating = document.querySelector("#storm-watch-rating");
  const status = document.querySelector("#storm-watch-status");
  const detail = document.querySelector("#storm-watch-detail");
  const region = expired(stormWatchData, "checked_at", hourlyFreshness) ? null : stormWatchData.resorts?.[featuredResort];
  const outlook = region?.outlook;
  const [color, symbol, label] = stormGrades[outlook?.grade] || stormGrades.unavailable;
  rating.className = `day-badge day-${color}`;
  rating.innerHTML = `<span aria-hidden="true">${symbol}</span> ${label}`;
  if (!region) {
    status.innerHTML = `<p>${stormReason("unavailable")}</p>`;
    detail.innerHTML = '<p>Check the public Pacific buoy network for current offshore conditions.</p><a href="https://www.ndbc.noaa.gov/">NOAA buoy network</a>';
    return;
  }
  const liveBuoys = region.buoys.filter(buoy => buoy.fresh && !expired(buoy, "at", 3));
  const timing = liveBuoys.find(buoy => buoy.id === region.timing_station);
  const offshore = !liveBuoys.length || !stormWatchData.comparison_run_at ? "Offshore timing unavailable."
    : region.mixed && liveBuoys.length > 1 ? "Buoys disagree on storm timing."
    : timing ? `${buoyTiming(timing.timing)} at ${escapeHTML(timing.name)}.`
    : "Buoys show no clear shift in storm timing.";
  const { mountain, moisture_kg_ms: moisture } = region;
  const freezing = mountain.freezing_m;
  const period = mountain.state === "wet"
    ? stormHours.formatRange(new Date(mountain.start_at), new Date(mountain.end_at)) : null;
  status.innerHTML = `<p>${stormReason(outlook?.reason, mountain.snow_cm)}</p>
    <p class="storm-watch-brief">${period ? `<strong>Storm window</strong> ${period} · ` : ""}${offshore}</p>`;
  const moistureText = moisture > 0 ? `Peak onshore moisture flow ${moisture} kg/(m·s)`
    : "Coastal moisture flow offshore or near zero";
  detail.innerHTML = `<div class="storm-watch-reading"><div><h4>Forecast details</h4>
    ${freezing ? `<p>Freezing level ${measure("altitude", freezing[0], { max: freezing[1] })} · Forecast elevation ${measure("altitude", resorts[featuredResort].elevation)}</p>` : ""}
    ${Number.isFinite(moisture) ? `<p>${moistureText}</p>` : ""}
    <p>The rating combines forecast snowfall and freezing level during the storm window.</p>
  </div><div><h4>Offshore observations</h4><div class="storm-watch-buoys">${region.buoys.map(buoyDetail).join("")}</div></div></div>
  <p class="storm-watch-meta">Checked ${stamp(stormWatchData.checked_at)}${stormWatchData.comparison_run_at ? ` · Buoys compared with the ${stamp(stormWatchData.comparison_run_at)} GFS run` : ""}.</p>
  <p class="storm-watch-meta">Timing refers to pressure passages at the buoys. Mountain windows and lower-atmosphere moisture come from GFS. <a href="data/storm-watch-verification.json">Verification archive</a></p>`;
}

async function loadStormWatch() {
  try {
    stormWatchData = await loadSource("storm-watch.json", 1);
  } catch {
    stormWatchData = null;
  }
  showStormWatch();
}
loadStormWatch();

function depthHistory(history) {
  if (history.length < 2) return "";
  const dayOffset = 86_400_000;
  const times = history.map(([day]) => Date.parse(day));
  const end = times.at(-1);
  const start = times[0];
  const upper = Math.max(20, Math.ceil(Math.max(...history.map(([, cm]) => cm)) / 20) * 20);
  const points = history.map(([, cm], index) => [
    (3 + 314 * (times[index] - start) / (end - start)).toFixed(1),
    (3 + 82 * (1 - cm / upper)).toFixed(1),
  ]);
  const line = points.map(([x, y], i) => `${times[i] - times[i - 1] === dayOffset ? "L" : "M"}${x} ${y}`).join(" ");
  const isolated = points.map(([x, y], i) => times[i] - times[i - 1] === dayOffset
    || times[i + 1] - times[i] === dayOffset ? "" : `<circle cx="${x}" cy="${y}" r="2"/>`).join("");
  const readings = history.map(([day, cm]) => `<tr><th scope="row">${formatDay(day)}</th><td>${measure("snow", cm)}</td></tr>`).reverse().join("");
  return `<details class="depth-history">
    <summary>View season history</summary>
    <figure class="depth-figure">
      <div class="depth-axis"><span>${measure("snow", upper)}</span><span>0</span></div>
      <svg class="depth-plot" viewBox="0 0 320 88" preserveAspectRatio="none" role="img" aria-label="Daily measured depth. Gaps indicate missing readings.">
        <path class="depth-gridline" d="M0 3H320 M0 44H320 M0 85H320"/>
        <path class="depth-line" d="${line}"/>${isolated}
      </svg>
      <figcaption><span>${formatDay(history[0][0])}</span><span>${formatDay(history.at(-1)[0])}</span></figcaption>
    </figure>
    <details class="depth-values"><summary>Daily readings</summary>
      <div class="depth-table" tabindex="0" role="region" aria-label="Daily measured snow depth readings">
        <table><thead><tr><th scope="col">Date</th><th scope="col">Depth</th></tr></thead><tbody>${readings}</tbody></table>
      </div>
    </details>
  </details>`;
}

function depthCard(report) {
  const { station, latest, change_7d_cm: change, history = [] } = report || {};
  const stale = latest && (report.retained || expired(latest, "at", 36));
  const changeLabel = Number.isFinite(change) ? `${change > 0 ? "+" : ""}${measure("snow", change)} over 7 days`
    : "7-day change unavailable";
  return `<div class="depth-reading">
    <span>Measured snow depth</span><strong>${latest ? measure("snow", latest.cm) : "—"}</strong>
  </div>
  <p class="depth-change">${latest ? changeLabel : "No recent reading"}${stale ? ' <span class="flag">Last known</span>' : ""}</p>
  ${station ? `<p class="depth-source"><a href="${escapeHTML(station.url)}">${escapeHTML(station.name)}</a> · ${measure("altitude", station.elevation_m)}
    ${latest ? `· <time datetime="${escapeHTML(latest.at)}">${stamp(latest.at)}</time>` : ""}</p>` : ""}
  ${depthHistory(history)}`;
}

async function showDepth() {
  let reports = {};
  try {
    const data = await loadSource("snow-depth.json", 1);
    reports = data.resorts || {};
  } catch { /* Weather forecasts remain usable if the depth snapshot is unavailable. */ }
  for (const card of document.querySelectorAll("[data-depth]")) card.innerHTML = depthCard(reports[card.dataset.depth]);
}

const terrainGrades = [
  ["double_black", "Double black", "◆◆"], ["black", "Black", "◆"],
  ["blue", "Blue", "■"], ["green", "Green", "●"],
];

function terrainCard(report) {
  const { lifts, runs, closed } = report || {};
  const stale = report && (expired(report, "checked_at", hourlyFreshness) || expired(report, "reported_at", 24));
  const unavailable = !lifts && !runs;
  const liftStatus = lifts ? `<strong>${lifts.open.length}</strong> ${lifts.open.length === 1 ? "lift" : "lifts"} open`
    : runs ? "Lift status not reported" : "Status not reported";
  const note = closed ? "Resort reported closed" : lifts?.scheduled
    ? `${lifts.scheduled} ${lifts.scheduled === 1 ? "lift" : "lifts"} scheduled` : "";
  const gradeCounts = terrainGrades.map(([key, name, symbol]) => `<div>
    <dt><span class="terrain-symbol terrain-${key}" aria-hidden="true">${symbol}</span> ${name}</dt>
    <dd>${runs ? runs[key].length : '<span aria-hidden="true">—</span><span class="sr-only">Not reported</span>'}</dd>
  </div>`).join("");
  const groups = [["Lifts", lifts?.open], ...terrainGrades.map(([key, name]) => [name, runs?.[key]])];
  const names = groups.filter(([, list]) => list?.length).map(([label, list]) =>
    `<dt>${label}</dt><dd>${list.map(escapeHTML).join(", ")}</dd>`).join("");
  const time = report && (unavailable ? report.checked_at : report.reported_at);
  return `<div class="terrain-countline">
    <p class="terrain-lifts">${liftStatus}</p>
    ${stale ? '<span class="flag">Last known</span>' : ""}
  </div>
  <p class="terrain-sublabel">Open runs</p>
  <dl class="terrain-grades">${gradeCounts}</dl>
  ${note ? `<p class="terrain-note">${note}</p>` : ""}
  ${names ? `<details class="terrain-details"><summary>See what’s open</summary><dl>${names}</dl></details>` : ""}
  ${time ? `<p class="terrain-time">${unavailable ? "Checked" : "Reported"} <time datetime="${escapeHTML(time)}">${stamp(time)}</time></p>` : ""}`;
}

async function showTerrain() {
  const cards = [...document.querySelectorAll("[data-terrain]")];
  let reports = {};
  try {
    const data = await loadSource("terrain.json", 1);
    reports = data.resorts || {};
  } catch { /* Keep the official reports available when the snapshot cannot load. */ }
  for (const card of cards) card.innerHTML = terrainCard(reports[card.dataset.terrain]);
}
showTerrain();

function roadStale(report, ageLimit = Infinity) {
  return !report || report.retained || !(age(report.checked_at) <= hourlyFreshness)
    || Boolean(report.reported_at && !(age(report.reported_at) <= ageLimit));
}

function roadSourceLine(report, agency, pass = false) {
  const checked = `Checked ${stamp(report.checked_at)}`;
  const reported = report.reported_at ? `Report issued ${stamp(report.reported_at)}` : "Agency report time unavailable";
  return `<p class="provenance">${agency} · ${checked}${pass ? ` · ${reported}` : ""}
    ${roadStale(report, pass ? 12 : Infinity) ? '<b class="flag">Stale</b>' : ""}</p>`;
}

const missingRoad = "<p>Road snapshot unavailable. Check the official report below.</p>";

function passCard(report) {
  if (!report) return missingRoad;
  const rows = [
    ["Road surface", report.surface],
    ["Weather at pass", report.weather],
    ...report.restrictions.map(item => [item.direction, item.text]),
  ];
  return `<dl>${rows.map(([key, value]) =>
    `<div><dt>${escapeHTML(key)}</dt><dd>${escapeHTML(value || "Not reported")}</dd></div>`).join("")}
    </dl>${roadSourceLine(report, "WSDOT", true)}`;
}

function driveBCEvents(events) {
  return `<ul class="road-events">${events.map(event => {
    const label = event.closure ? "Closure notice" : event.type.replaceAll("_", " ").toLowerCase();
    return `<li><strong class="${event.closure ? "closure" : ""}">${escapeHTML(label.charAt(0).toUpperCase() + label.slice(1))}</strong>
      <p>${escapeHTML(event.description)}</p>${event.updated_at
        ? `<time datetime="${escapeHTML(event.updated_at)}">Notice updated ${stamp(event.updated_at)}</time>` : ""}</li>`;
  }).join("")}</ul>`;
}

function whistlerRoadCard(report) {
  if (!report) return missingRoad;
  const events = report.events;
  const content = events.length ? driveBCEvents(events.slice(0, 3))
    : `<p>${roadStale(report)
      ? "The retained snapshot had no posted events. Current conditions are unavailable."
      : "No events were posted for this segment in the latest check. Road surface conditions may still vary."}</p>`;
  const more = events.length > 3 ? `<details><summary>Show ${events.length - 3} more notices</summary>
    ${driveBCEvents(events.slice(3))}</details>` : "";
  return content + more + roadSourceLine(report, "DriveBC");
}

async function showRoads() {
  const status = document.querySelector("#road-freshness");
  try {
    const data = await loadSource("roads.json", 1);
    const cards = {};
    for (const key of ["crystal", "stevens", "chinook"]) cards[key] = passCard(data.passes[key]);
    cards.whistler = whistlerRoadCard(data.whistler);
    for (const [key, html] of Object.entries(cards)) {
      document.querySelector(`[data-road="${key}"]`).innerHTML = html;
    }
    status.textContent = data.attempted_at
      ? `Sources checked ${stamp(data.attempted_at)}. Each report shows its own check time.`
      : "No road snapshot has been published yet.";
  } catch {
    status.textContent = "Driving snapshot unavailable. Official road links are still available.";
  }
}
showRoads();
