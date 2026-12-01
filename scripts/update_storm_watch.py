#!/usr/bin/env python3
"""Compare measured offshore pressure passages with an earlier GFS run."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from math import exp, radians, sin
from pathlib import Path
from statistics import median
from urllib.parse import urlencode

from scripts.update_forecast import HOUR, PACIFIC, RESORTS, VANCOUVER, local_hour, number, request, window

DATA = Path(__file__).resolve().parents[1] / "data"
VERIFICATION = "storm-watch-verification.json"
PUBLIC_DATA = "https://imthil.github.io/pnw-ski-intelligence/data/"
LIVE = "https://api.open-meteo.com/v1/forecast"
SINGLE_RUN = "https://single-runs-api.open-meteo.com/v1/forecast"
NDBC = "https://www.ndbc.noaa.gov/data/realtime2/"
STATIONS = {
    "46041": ("Cape Elizabeth", 47.352, -124.739),
    "46005": ("West Washington", 46.147, -131.077),
    "46206": ("La Perouse Bank", 48.835, -125.998),
    "46036": ("South Nomad", 48.355, -133.938),
}
REGIONS = {"crystal": ("46041", "46005"), "stevens": ("46041", "46005"), "whistler": ("46206", "46036")}
OFFSHORE = ("pressure_msl", "wind_speed_10m", "wind_direction_10m")
MOUNTAIN = ("precipitation", "snowfall", "freezing_level_height")
LEVELS = (925, 850, 700)
MOISTURE = tuple(f"{field}_{level}hPa" for level in LEVELS for field in
                 ("temperature", "relative_humidity", "wind_speed", "wind_direction"))
ERRORS = (OSError, ValueError, KeyError, TypeError, IndexError, OverflowError, AttributeError)


def stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def bounded(value, low, high):
    return number(value) and low <= value <= high


def parse_buoy(document, now):
    lines = iter(document.splitlines())
    header = next(lines, "").lstrip("#").split()
    names = ("YY", "MM", "DD", "hh", "mm", "PRES", "WSPD", "WDIR")
    if not all(name in header for name in names):
        raise ValueError("Missing NDBC measurement columns")
    columns = [header.index(name) for name in names]
    rows = {}
    for line in lines:
        if line.startswith("#"):
            continue
        fields = line.split()
        try:
            year, month, day, hour, minute = (int(fields[i]) for i in columns[:5])
            observed = int(datetime(year, month, day, hour, minute, tzinfo=timezone.utc).timestamp())
        except (ValueError, IndexError):
            continue
        if not now - 30 * HOUR <= observed <= now:
            continue
        try:
            pressure, speed, direction = [float(fields[i]) if i < len(fields) and fields[i] != "MM" else None
                                          for i in columns[5:]]
        except ValueError:
            continue
        if not bounded(pressure, 870, 1085):
            continue
        slot = ((observed + HOUR // 2) // HOUR) * HOUR
        distance = abs(observed - slot)
        if distance > 20 * 60 or (slot in rows and distance >= abs(rows[slot][3] - slot)):
            continue
        rows[slot] = (pressure, speed if bounded(speed, 0, 75) else None,
                      direction if bounded(direction, 0, 360) else None, observed)
    return rows


def forecast_points(points, variables, *, run=None):
    keys = list(points)
    params = {"latitude": ",".join(str(p[0]) for p in points.values()),
              "longitude": ",".join(str(p[1]) for p in points.values()),
              "elevation": ",".join(str(p[2]) for p in points.values()),
              "models": "gfs_global", "cell_selection": "nearest",
              "hourly": ",".join(variables), "wind_speed_unit": "ms", "timezone": "GMT", "timeformat": "unixtime"}
    if run is not None:
        params["run"] = datetime.fromtimestamp(run, timezone.utc).strftime("%Y-%m-%dT%H:%M")
    else:
        params.update(past_hours=8, forecast_hours=56)
    result = request(f"{SINGLE_RUN if run is not None else LIVE}?{urlencode(params)}")
    if not isinstance(result, list) or len(result) != len(keys):
        raise ValueError("Forecast point count mismatch")
    by_key = {}
    for key, entry in zip(keys, result):
        lat, lon, _ = points[key]
        if abs(entry["latitude"] - lat) > .4 or abs(entry["longitude"] - lon) > .4:
            raise ValueError("Forecast grid point mismatch")
        hourly = entry["hourly"]
        if run is not None and hourly["time"][0] != run:
            raise ValueError("Archived GFS run time mismatch")
        by_key[key] = dict(zip(hourly["time"], zip(*(hourly[var] for var in variables), strict=True), strict=True))
    return by_key


def passages(rows, start, end):
    """A pressure trough with a fall, a recovery and onshore surface wind."""
    matches = []
    for hour in sorted(hour for hour in rows if start <= hour <= end):
        samples = [rows.get(hour + offset * HOUR) for offset in range(-3, 4)]
        if any(row is None or not number(row[0]) for row in samples):
            continue
        pressure = samples[3][0]
        # Break tied minima at the first hour to avoid duplicate events.
        if min(row[0] for row in samples[:3]) <= pressure or min(row[0] for row in samples[4:]) < pressure:
            continue
        if samples[0][0] - pressure < 1.8 or samples[-1][0] - pressure < 1.0:
            continue
        if any(bounded(row[1], 5, 75) and bounded(row[2], 190, 320) for row in samples[2:5]):
            matches.append((hour, pressure))
    return matches


def timing_match(rows, model, run, now):
    if not rows or not model or run is None:
        return None
    observed = passages(rows, max(run + 8 * HOUR, now - 16 * HOUR), now)
    expected = passages(model, run + 8 * HOUR, now + 9 * HOUR)
    for at, pressure in reversed(observed):
        possible = sorted((abs(at - other), other) for other, forecast_pressure in expected
                          if abs(at - other) <= 9 * HOUR and abs(pressure - forecast_pressure) <= 8)
        if not possible or (len(possible) > 1 and possible[1][0] - possible[0][0] <= 2 * HOUR):
            continue
        matched = possible[0][1]
        return {"observed_at": stamp(rows[at][3]), "expected_at": stamp(matched), "offset_h": (at - matched) // HOUR}
    return None


def moisture_transport(values):
    """Eastward transport in the 925–700 hPa layer, in kg/(m s)."""
    components = []
    for i, pressure in enumerate(LEVELS):
        temperature, humidity, speed, direction = values[i * 4:i * 4 + 4]
        if not (bounded(temperature, -85, 55) and bounded(humidity, 0, 100)
                and bounded(speed, 0, 140) and bounded(direction, 0, 360)):
            return None
        vapor_pressure = humidity / 100 * 6.112 * exp(17.67 * temperature / (temperature + 243.5))
        specific_humidity = .622 * vapor_pressure / (pressure - .378 * vapor_pressure)
        components.append(specific_humidity * -speed * sin(radians(direction)))
    return sum((components[i] + components[i + 1]) / 2 * (pressure - LEVELS[i + 1]) * 100 / 9.80665
               for i, pressure in enumerate(LEVELS[:-1]))


def mountain_window(rows, now):
    hours = window(now // HOUR * HOUR, now // HOUR * HOUR + 48 * HOUR, accumulation=True)
    if not all(hour in rows and bounded(rows[hour][0], 0, 250) for hour in hours):
        return {"state": "unavailable"}
    starts = list(hours)[:-11]
    start = max(starts, key=lambda first: sum(rows[first + offset * HOUR][0] for offset in range(12)))
    best = [rows[start + i * HOUR] for i in range(12)]
    if sum(row[0] for row in best) < 4:
        return {"state": "quiet"}
    end = start + 11 * HOUR
    # Include freezing levels for the hours actually forecast to be wet.
    levels = [row[2] for row in best if row[0] >= .2 and bounded(row[2], 0, 9000)]
    snow = round(sum(row[1] for row in best), 1) if all(bounded(row[1], 0, 250) for row in best) else None
    return {"state": "wet", "start_at": stamp(start - HOUR), "end_at": stamp(end),
            "freezing_m": [round(min(levels)), round(max(levels))] if levels else None, "snow_cm": snow}


def snow_outlook(mountain, elevation):
    if mountain["state"] == "quiet":
        return {"grade": "poor", "reason": "quiet"}
    snow = mountain.get("snow_cm")
    if snow is None:
        return {"grade": "unavailable", "reason": "unavailable"}
    if snow < 2:
        return {"grade": "poor", "reason": "little_snow"}
    freezing = mountain.get("freezing_m")
    if not freezing:
        return {"grade": "mixed", "reason": "missing_freezing"}
    if freezing[1] >= elevation - 150:
        return {"grade": "mixed", "reason": "near_freezing"}
    if snow >= 5:
        return {"grade": "good", "reason": "cold_snow"}
    return {"grade": "mixed", "reason": "modest_snow"}


def summarize_region(station_ids, buoys, mountains, moisture, now, elevation):
    stations = [buoys[station] for station in station_ids]
    wet = mountain_window(mountains, now)
    signals = [station for station in stations if station["timing"]]
    offsets = [station["timing"]["offset_h"] for station in signals]
    mixed = len(offsets) == 2 and abs(offsets[0] - offsets[1]) > 3
    coast = stations[0]["timing"]
    # Hour shifts go only into the research archive and require a coastal match.
    shift = max(-6, min(6, coast["offset_h"])) if coast and not mixed and abs(coast["offset_h"]) >= 3 else 0
    values = [moisture_transport(row) for hour, row in moisture.items() if now <= hour <= now + 48 * HOUR]
    present = [value for value in values if value is not None]
    transport = round(max(present)) if present else None
    return {"mountain": wet, "outlook": snow_outlook(wet, elevation),
            "buoys": stations, "mixed": mixed, "moisture_kg_ms": transport,
            "timing_station": signals[0]["id"] if signals and not mixed else None}, shift


def outcome_candidate(key, hours, shift, issued):
    zone = VANCOUVER if key == "whistler" else PACIFIC
    day = datetime.fromtimestamp(issued, zone).date() + timedelta(days=1)
    end = local_hour(day, 8, zone)
    if end - 24 * HOUR < issued:
        end = local_hour(day + timedelta(days=1), 8, zone)
    start = end - 24 * HOUR
    if not issued <= start or end - issued > 48 * HOUR:
        return None

    def total(offset):
        values = [hours.get(t - offset * HOUR, (None, None, None))[1]
                  for t in window(start, end, accumulation=True)]
        return round(sum(values), 2) if all(bounded(value, 0, 250) for value in values) else None

    baseline, trial = total(0), total(shift)
    if baseline is None or trial is None:
        return None
    return {"resort": key, "issued_at": stamp(issued), "start_at": stamp(start), "end_at": stamp(end),
            "gfs_cm": baseline, "trial_cm": trial, "shift_h": shift}


def result(future, name):
    try:
        return future.result()
    except ERRORS as error:
        print(f"{name} unavailable ({type(error).__name__}).")
        return {}


def fetch_buoy(station, now):
    return parse_buoy(request(f"{NDBC}{station}.txt", raw=True), now)


def build(now):
    coast_points = {key: (lat, lon, "nan") for key, (_, lat, lon) in STATIONS.items()}
    moisture_points = {key: coast_points[key] for key in ("46041", "46206")}
    live_points = {**RESORTS, **moisture_points}
    run = (now - 24 * HOUR) // (6 * HOUR) * (6 * HOUR)
    with ThreadPoolExecutor(max_workers=6) as executor:
        observations = {station: executor.submit(fetch_buoy, station, now) for station in STATIONS}
        archived = executor.submit(forecast_points, coast_points, OFFSHORE, run=run)
        forecast = executor.submit(forecast_points, live_points, (*MOUNTAIN, *MOISTURE))
        prior = result(archived, "Earlier GFS buoy forecast")
        latest = result(forecast, "Resort and coastal GFS forecast")
        buoys = {}
        for key, task in observations.items():
            rows = result(task, f"Buoy {key}")
            recent = max(rows.values(), key=lambda row: row[3], default=None)
            fresh = recent and now - recent[3] <= 3 * HOUR
            past = rows.get(((recent[3] + HOUR // 2) // HOUR - 3) * HOUR) if recent else None
            buoys[key] = {"id": key, "name": STATIONS[key][0], "at": stamp(recent[3]) if recent else None,
                          "pressure_hpa": recent[0] if recent else None,
                          "pressure_change_hpa": round(recent[0] - past[0], 1) if past else None,
                          "wind_kmh": round(recent[1] * 3.6) if recent and recent[1] is not None else None,
                          "wind_from_deg": recent[2] if recent else None, "fresh": bool(fresh),
                          "timing": timing_match(rows, prior.get(key), run, now) if fresh else None}
    reports, candidates = {}, []
    for key, stations in REGIONS.items():
        rows = {hour: values[:len(MOUNTAIN)] for hour, values in latest.get(key, {}).items()}
        water = {hour: values[len(MOUNTAIN):] for hour, values in latest.get(stations[0], {}).items()}
        reports[key], shift = summarize_region(stations, buoys, rows, water, now, RESORTS[key][2])
        candidate = outcome_candidate(key, rows, shift, now)
        if candidate:
            candidates.append(candidate)
    return {"schema": 1, "checked_at": stamp(now), "comparison_run_at": stamp(run) if prior else None,
            "resorts": reports}, candidates


def read_snapshot(filename):
    try:
        payload = json.loads((DATA / filename).read_text(encoding="utf-8"))
        return payload if payload.get("schema") == 1 else {}
    except ERRORS:
        return {}


def merge_verification(prior, candidates, reports, now):
    since = stamp(now - 366 * 24 * HOUR)
    forecast = {}
    for case in [*prior.get("forecast_cases", []), *candidates]:
        issue = case["issued_at"]
        if issue >= since:
            bucket = issue[:10], int(issue[11:13]) // 6
            forecast.setdefault((case["resort"], bucket, case["end_at"]), case)
    raw = {}
    for record in [*prior.get("source_reports", []), *reports]:
        if record["at"] >= since:
            raw.setdefault((record["resort"], record["at"]), record)
    return {"schema": 1, "forecast_cases": list(forecast.values()), "source_reports": list(raw.values())}


def write_snapshot(filename, data):
    output = DATA / filename
    temporary = output.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    temporary.replace(output)


def load_verification():
    prior = read_snapshot(VERIFICATION)
    if not prior.get("forecast_cases") and not prior.get("source_reports"):
        try:
            published = request(f"{PUBLIC_DATA}{VERIFICATION}")
            if published.get("schema") == 1:
                prior = published
        except ERRORS:
            pass
    return prior


def verification(now, prior, candidates, snow):
    reports = [{"resort": key, **report["new_snow_report"], "station": report["station"]["name"]}
               for key, report in snow.get("resorts", {}).items() if report.get("new_snow_report")]
    return merge_verification(prior, candidates, reports, now)


def main():
    now = int(datetime.now(timezone.utc).timestamp())
    watch, candidates = build(now)
    write_snapshot("storm-watch.json", watch)
    write_snapshot(VERIFICATION, verification(now, load_verification(), candidates, read_snapshot("snow-depth.json")))
    print(f"Storm watch checked {len(STATIONS)} buoys and archived {len(candidates)} forecast cases.")


if __name__ == "__main__":
    main()
