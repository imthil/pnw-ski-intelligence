#!/usr/bin/env python3
"""Collect measured snow depth and retain one reading per local day."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from scripts.update_forecast import number, request

OUT = Path(__file__).resolve().parents[1] / "data/snow-depth.json"
PUBLISHED = "https://imthil.github.io/pnw-ski-intelligence/data/snow-depth.json"
PACIFIC = ZoneInfo("America/Los_Angeles")
WHISTLER_ARCHIVE = "https://whistlerpeak.com/snow/history/"
STATIONS = {
    "crystal": {"id": "nwac:27", "name": "Green Valley", "elevation_m": 1899, "source": "NWAC",
                "url": "https://nwac.us/weather/stations/crystal-mt-green-valley"},
    "stevens": {"id": "nwac:50", "name": "Brooks Chair", "elevation_m": 1463, "source": "NWAC",
                "url": "https://nwac.us/weather/stations/stevens-pass-brooks"},
    "whistler": {"id": "whistler-resort", "name": "Pig Alley snow plot", "elevation_m": 1650,
                 "source": "Whistler Blackcomb", "archive_url": WHISTLER_ARCHIVE,
                 "url": "https://www.whistlerblackcomb.com/the-mountain/mountain-conditions/snow-and-weather-report.aspx"},
}
NEXT_CHUNK = re.compile(r"<script>self\.__next_f\.push\(")
RESORT_REPORT = re.compile(r"\bFR\.snowReportData\s*=\s*(?=\{)")
PROVIDER_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError)


def depth(value):
    return value if number(value) and 0 <= value <= 600 else None


def local_day(observed_at):
    return observed_at.astimezone(PACIFIC).date()


def parse_nwac(document, station_id, variable="snow_depth"):
    decoder = json.JSONDecoder()
    field = f"{station_id}_{variable}"
    marker = '"metric":'
    for match in NEXT_CHUNK.finditer(document):
        chunk, _ = decoder.raw_decode(document, match.end())
        if len(chunk) < 2 or not isinstance(chunk[1], str) or marker not in chunk[1]:
            continue
        text = chunk[1]
        metric, _ = decoder.raw_decode(text, text.index(marker) + len(marker))
        if not isinstance(metric, dict) or not any(column["key"] == field and column["unit"] == "cm"
                                                  for column in metric.get("columns", [])):
            continue
        readings = []
        for row in metric["rows"]:
            value = depth(row["values"].get(field))
            if value is not None:
                readings.append((datetime.fromtimestamp(row["timestamp"] / 1000, timezone.utc), value))
        if readings:
            return readings
    raise ValueError("No measured station depths")


def parse_whistler_report(document, variable="BaseDepth"):
    match = RESORT_REPORT.search(document)
    if not match:
        raise ValueError("Resort snow report missing")
    feed, _ = json.JSONDecoder().raw_decode(document, match.end())
    value = depth(float(feed[variable]["Centimeters"]))
    if value is None:
        raise ValueError("Resort snow depth missing")
    when = re.fullmatch(r"Updated (.+) (PST|PDT)", feed["LastUpdatedText"].strip())
    if when is None:
        raise ValueError("Resort observation time missing")
    offset = -8 if when[2] == "PST" else -7
    observed = datetime.strptime(when[1], "%B %d, %Y at %I:%M %p").replace(
        tzinfo=timezone(timedelta(hours=offset)))
    return observed.astimezone(timezone.utc), value


def parse_whistler_archive(document, latest_day):
    readings = {}
    for row in re.split(r"<div class=['\"]dayData['\"]>", document)[1:]:
        label = re.match(r"\s*([A-Z][a-z]{2} \d{1,2})\s*</div>", row)
        base = re.search(r"<div class=['\"]baseData['\"]>\s*(\d+(?:\.\d+)?)\s*<span[^>]*>cm</span>", row)
        if not label or not base:
            continue
        # The rolling report omits a year. Resolve labels within its current 90-day window.
        month_day = datetime.strptime(f"2000 {label[1]}", "%Y %b %d").date()
        year = latest_day.year - ((month_day.month, month_day.day) > (latest_day.month, latest_day.day))
        try:
            day = date(year, month_day.month, month_day.day)
        except ValueError:
            continue
        value = depth(float(base[1]))
        if value is not None and (latest_day - day).days <= 90:
            readings.setdefault(day.isoformat(), value)
    return readings


def fresh_snow_report(document, station, now):
    try:
        if station["id"] == "whistler-resort":
            readings = [parse_whistler_report(document, "TwentyFourHourSnowfall")]
            field = "Whistler-resort-24-hour-report"
        else:
            readings = parse_nwac(document, station["id"], "snow_depth_24h")
            field = "NWAC-24Sno-board"
        at, cm = max((at, cm) for at, cm in readings if at <= now and cm <= 250)
        return {"at": at.isoformat(), "cm": cm, "field": field}
    except PROVIDER_ERRORS:
        return None


def fetch_station(station, previous, now):
    if station["id"] != "whistler-resort":
        period = "7d" if previous.get("history") else "30d"
        document = request(f"{station['url']}?range=table&period={period}", raw=True)
        return parse_nwac(document, station["id"]), {}, fresh_snow_report(document, station, now)

    document = request(station["url"], raw=True)
    current = parse_whistler_report(document)
    try:
        archive = request(f"{WHISTLER_ARCHIVE}block-history-grid.php", raw=True)
        history = parse_whistler_archive(archive, local_day(now))
    except PROVIDER_ERRORS as error:
        print(f"Whistler daily depth archive unavailable ({type(error).__name__}).")
        history = {}
    return [current], history, fresh_snow_report(document, station, now)


def make_report(station, previous, observed, archive, now):
    today = local_day(now)
    season = date(today.year - (today.month < 10), 10, 1).isoformat()
    daily = {day: cm for day, cm in previous.get("history", []) if depth(cm) is not None}
    daily.update(archive)
    recent = sorted(reading for reading in observed if reading[0] <= now + timedelta(minutes=15))
    known = previous.get("latest")
    retained = not recent or bool(known and datetime.fromisoformat(known["at"]) > recent[-1][0])
    for at, cm in recent:
        daily[local_day(at).isoformat()] = cm
    latest = known if retained else {"at": recent[-1][0].isoformat(), "cm": recent[-1][1]}
    if latest:
        observed_day = local_day(datetime.fromisoformat(latest["at"]))
        daily[observed_day.isoformat()] = latest["cm"]
        prior = daily.get((observed_day - timedelta(days=7)).isoformat())
        delta = round(latest["cm"] - prior, 2) if prior is not None else None
    else:
        delta = None
    history = sorted((day, cm) for day, cm in daily.items() if season <= day <= today.isoformat())
    return {"station": station, "latest": latest, "change_7d_cm": delta, "history": history, "retained": retained}


def build(now, previous):
    reports = {}
    with ThreadPoolExecutor(max_workers=3) as executor:
        priors = {key: previous.get("resorts", {}).get(key) or {} for key in STATIONS}
        for key, prior in priors.items():
            if prior.get("station", {}).get("id") != STATIONS[key]["id"]:
                priors[key] = {}
        tasks = {key: executor.submit(fetch_station, station, priors[key], now) for key, station in STATIONS.items()}
        for key, task in tasks.items():
            try:
                observed, archive, snow_report = task.result()
            except PROVIDER_ERRORS as error:
                print(f"{key} measured snow depth unavailable ({type(error).__name__}).")
                observed, archive, snow_report = [], {}, None
            reports[key] = make_report(STATIONS[key], priors[key], observed, archive, now)
            if snow_report:
                reports[key]["new_snow_report"] = snow_report
    return {"schema": 1, "resorts": reports}


def load_previous():
    try:
        local = json.loads(OUT.read_text(encoding="utf-8"))
        if local.get("schema") == 1 and local.get("resorts"):
            return local
    except (OSError, ValueError):
        pass
    # The published snapshot restores daily history if the Actions cache expires.
    try:
        published = request(PUBLISHED)
        if published.get("schema") == 1:
            return published
    except PROVIDER_ERRORS:
        pass
    return {}


def main():
    result = build(datetime.now(timezone.utc), load_previous())
    temporary = OUT.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(OUT)
    for key, report in result["resorts"].items():
        print(f"{key}: {len(report['history'])} seasonal days" + (" (retained)" if report["retained"] else ""))


if __name__ == "__main__":
    main()
