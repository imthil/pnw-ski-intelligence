const resorts = {
  crystal: { name: "Crystal Mountain", region: "Washington", elevation: "1,701 m", agency: "NWS point forecast" },
  stevens: { name: "Stevens Pass", region: "Washington", elevation: "1,500 m", agency: "NWS point forecast" },
  whistler: { name: "Whistler Blackcomb", region: "British Columbia", elevation: "1,850 m", agency: "Environment Canada · village" },
};
const tripDates = ["2027-03-05", "2027-03-06", "2027-03-07"];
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
const weekday = new Intl.DateTimeFormat("en-US", { timeZone: "UTC", weekday: "short" });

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
const metric = (value, unit) => value == null ? "—" : escapeHTML(value) + " " + unit;
const range = value => value ? metric(value.join("–"), "cm") : "—";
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
  return `<span class="day-badge day-${status.key}"><span aria-hidden="true">${status.mark}</span> ${status.label}</span>`;
}

function weekStrip(days, stale) {
  return `<ul class="week-strip" role="list" aria-label="Daily favorable ski-weather odds">
    ${days.map(day => {
      const status = dayStatus(day.favorable, stale);
      const chance = !stale && day.favorable ? `${percent(day.favorable)}%` : "—";
      const fullDate = formatDay(day.date);
      const hint = `${fullDate}: ${status.label}${chance === "—" ? "" : ` · ${chance} favorable odds`}`;
      return `<li class="day-tile day-${status.key}" title="${escapeHTML(hint)}">
        <span class="sr-only">${escapeHTML(hint)}</span>
        <time datetime="${escapeHTML(day.date)}" aria-hidden="true">${weekday.format(new Date(day.date + "T12:00:00Z"))}</time>
        <span class="day-tile-mark" aria-hidden="true">${status.mark}</span>
        <span class="day-tile-value" aria-hidden="true">${chance}</span>
      </li>`;
    }).join("")}
  </ul>`;
}

function dailyTable(days, name, stale) {
  if (!days.length) return "";
  const rows = days.map(d => `<tr>
    <th scope="row">${formatDay(d.date)}</th><td>${range(d.snow_cm)}</td>
    <td>${odds(d.powder)}</td>
    <td><div class="daily-favorable"><span>${odds(d.favorable)}</span>${dayBadge(d.favorable, stale)}</div></td>
    <td>${metric(d.daytime_high_c, "°C")}</td>
    <td>${metric(d.daytime_peak_wind_kmh, "km/h")}</td>
    <td>${metric(d.freezing_m, "m")}</td></tr>`).join("");
  return `<p class="table-hint">Scroll across for wind and freezing level.</p>
    <div class="table-scroll" tabindex="0" role="region" aria-label="Daily forecast for ${escapeHTML(name)}">
    <table class="daily-table"><thead><tr><th scope="col">Day</th><th scope="col">Snow by 8 a.m.</th>
      <th scope="col">Powder</th><th scope="col">Favorable</th><th scope="col">High</th>
      <th scope="col">Peak wind</th><th scope="col">Freezing level</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

function officialForecast(agency, source) {
  if (!source) return `<p class="provenance">${agency} · Unavailable</p>`;
  const stale = expired(source, "issued_at", 24) || Date.parse(source.valid_until) < Date.now();
  return `<details class="official-forecast">
    <summary>${agency} ${stale ? '<b class="flag">Stale</b>' : ""}</summary>
    <p class="provenance">Issued ${stamp(source.issued_at)}</p>
    <p><strong>${escapeHTML(source.period)}</strong> · ${escapeHTML(source.text)}</p></details>`;
}

function mountainCards(key, data) {
  const { name, region, elevation, agency } = resorts[key];
  const { ensemble, official } = data;
  const days = ensemble?.days.filter(day => day.date >= today()) || [];
  const available = Boolean(days.length);
  const stale = expired(ensemble, "fetched_at", 36);
  const storm = ensemble?.storm;
  const stormText = storm && Date.parse(storm.end) > Date.now()
    ? `${stamp(storm.start)} to ${stamp(storm.end)} · ${range(storm.snow_cm)}`
    : "No upcoming window in this snapshot.";
  const dateRange = available ? `${formatDay(ensemble.days[0].date)} to ${formatDay(ensemble.days.at(-1).date)}` : "";
  const flag = stale || !available ? `<span class="flag">${available ? "Stale" : "Unavailable"}</span>` : "";
  const target = `forecast-${key}`;
  const summary = `<article class="resort-card">
    <div class="resort-heading"><div><p class="location">${region}</p><h3>${name}</h3></div>${flag}</div>
    <dl class="resort-metric"><dt>7-day snow</dt><dd>${available ? range(ensemble.snow_cm) : "—"}</dd></dl>
    <p class="resort-meta">${available ? dateRange : "Forecast unavailable"}</p>
    ${available ? weekStrip(days, stale) : ""}
    <a class="card-link" href="#${target}" data-forecast="${target}" aria-label="View daily forecast for ${name}">View daily forecast</a>
  </article>`;
  const detail = `<details class="forecast-panel">
    <summary id="${target}"><span>${name}</span> <span class="summary-meta">Daily outlook</span></summary>
    <div class="forecast-content">
      <p class="provenance">Forecast elevation ${elevation}${ensemble ? ` · GEFS retrieved ${stamp(ensemble.fetched_at)}` : ""} ${flag}</p>
      ${available ? `<p class="storm"><strong>Strongest 12-hour snow window</strong> ${stormText}</p>${dailyTable(days, name, stale)}`
        : "<p>No usable ensemble guidance for upcoming dates.</p>"}
      ${officialForecast(agency, official)}
    </div>
  </details>`;
  return { summary, detail };
}

function weekendOdds(value) {
  if (!value) return odds(value);
  const percent = Math.max(0, Math.min(100, 100 * value.hits / value.members));
  return `<span class="weekend-odds">${odds(value)}</span>
    <span class="odds-track" aria-hidden="true"><span style="width:${percent}%"></span></span>`;
}

function showWeekend(data) {
  const { weekend_dates: dates, weekend_leaders: leaders, note } = data;
  const verdict = document.querySelector("#weekend-verdict");
  const comparison = document.querySelector("#weekend-call");
  if (!dates?.length || dates[0] < today()) {
    verdict.textContent = "Waiting for a current weekend snapshot.";
    verdict.classList.remove("has-leader");
    comparison.innerHTML = "";
    return;
  }
  document.querySelector("#weekend-dates").textContent = dates.map(formatDay).join(" + ");
  const rows = Object.entries(resorts).map(([key, resort]) => {
    const source = data.resorts[key]?.ensemble;
    const eligible = !expired(source, "fetched_at", 36) && source.weekend?.dates.join() === dates.join();
    return { key, name: resort.name, stats: eligible ? source.weekend : null };
  });
  const complete = leaders.length && rows.every(row => row.stats);
  const heading = complete
    ? `${leaders.map(key => resorts[key].name).join(", ")} ${leaders.length > 1 ? "tie for the lead" : "leads"}`
    : "Comparison unavailable";
  verdict.textContent = heading;
  verdict.classList.toggle("has-leader", Boolean(complete));
  comparison.innerHTML = `<table class="weekend-table" aria-label="Weekend ski weather odds">
    <thead><tr><th scope="col">Resort</th><th scope="col">Favorable</th><th scope="col">Powder</th></tr></thead>
    <tbody>${rows.map(row => `<tr class="${complete && leaders.includes(row.key) ? "is-leader" : ""}"><th scope="row">${row.name}</th>
      <td>${weekendOdds(row.stats?.favorable)}</td><td>${weekendOdds(row.stats?.powder)}</td></tr>`).join("")}</tbody></table>
    ${complete && note?.kind === "gemini" ? `<p class="provenance">Gemini summary · ${escapeHTML(note.text)}</p>` : ""}`;
}

function showTrip(data) {
  const output = document.querySelector("#trip-forecast");
  if (today() > tripDates.at(-1)) {
    output.textContent = "These trip dates have passed.";
    return;
  }
  const ensemble = data.resorts.whistler?.ensemble;
  const days = ensemble?.trip_days.filter(day => day.date >= today()) || [];
  if (days.length) {
    const stale = expired(ensemble, "fetched_at", 36);
    output.innerHTML = `<p>${stale ? "Stale snapshot · " : ""}GEFS retrieved ${stamp(ensemble.fetched_at)}.
      March 5–7 dates appear individually as they enter range.</p>${dailyTable(days, "the Whistler trip", stale)}`;
  } else if (today() >= "2027-02-26") {
    output.textContent = "A Whistler ensemble forecast for the trip dates is currently unavailable. Check the official village and alpine forecasts below.";
  }
}

function openForecast(target, scroll = false) {
  if (!/^forecast-(crystal|stevens|whistler)$/.test(target)) return;
  const summary = document.getElementById(target);
  if (!summary) return;
  summary.closest("details").open = true;
  if (scroll) summary.scrollIntoView();
}

document.querySelector("#resort-grid").addEventListener("click", event => {
  const link = event.target.closest("[data-forecast]");
  if (link) openForecast(link.dataset.forecast);
});

function render(data, failed = false) {
  const cards = Object.keys(resorts).map(key => mountainCards(key, data.resorts[key] || {}));
  document.querySelector("#resort-grid").innerHTML = cards.map(card => card.summary).join("");
  document.querySelector("#forecast-details").innerHTML = cards.map(card => card.detail).join("");
  const current = Object.values(data.resorts).filter(r => !expired(r.ensemble, "fetched_at", 36)).length;
  const pulse = document.querySelector(".pulse");
  pulse.hidden = false;
  pulse.classList.toggle("stale", current < 3);
  const attempt = data.attempted_at ? ` · Last run ${stamp(data.attempted_at)}` : "";
  document.querySelector("#freshness").textContent = current === 3
    ? `Current ensemble guidance for all three resorts${attempt}`
    : `${failed ? "Forecast file unavailable" : current ? "Partial ensemble coverage" : "No current ensemble coverage"}${attempt}`;
  showWeekend(data);
  showTrip(data);
  openForecast(location.hash.slice(1), true);
}

async function boot() {
  try {
    const response = await fetch("data/forecast.json", { cache: "no-cache" });
    if (!response.ok) throw new Error("Forecast fetch failed");
    const data = await response.json();
    if (data.schema !== 2) throw new Error("Unsupported forecast schema");
    render(data);
  } catch {
    render({ resorts: {}, weekend_leaders: [] }, true);
  }
}
boot();

function roadStale(report, ageLimit = Infinity) {
  return !report || report.retained || !(age(report.checked_at) <= 2.5)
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
    const response = await fetch("data/roads.json", { cache: "no-cache" });
    if (!response.ok) throw new Error("Road snapshot fetch failed");
    const data = await response.json();
    if (data.schema !== 1) throw new Error("Unsupported road snapshot schema");
    const cards = {};
    for (const key of ["crystal", "stevens", "chinook"]) cards[key] = passCard(data.passes[key]);
    cards.whistler = whistlerRoadCard(data.whistler);
    for (const [key, html] of Object.entries(cards)) {
      document.querySelector(`[data-road="${key}"]`).innerHTML = html;
    }
    status.textContent = data.attempted_at
      ? `Snapshot attempted ${stamp(data.attempted_at)}. Each report shows its own check time.`
      : "No road snapshot has been published yet.";
  } catch {
    status.textContent = "Driving snapshot unavailable. Official road links are still available.";
  }
}
showRoads();
