#!/usr/bin/env python3
"""Generate a static, timestamped ski forecast. Uses only the standard library."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import date, datetime, time, timedelta, timezone
from html import unescape
from http.client import IncompleteRead
import json
import math
import os
from pathlib import Path
import re
from statistics import median
from threading import BoundedSemaphore
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/forecast.json"
API = "https://ensemble-api.open-meteo.com/v1/ensemble"
MODEL = "ncep_gefs_seamless"
VARIABLES = ("snowfall", "temperature_2m", "wind_speed_10m", "freezing_level_height")
PACIFIC = ZoneInfo("America/Los_Angeles")
VANCOUVER = ZoneInfo("America/Vancouver")
MIN_MEMBERS = 20
HOUR = 3600
RESORTS = {
    "crystal": (46.9354, -121.4741, 1701),
    "stevens": (47.7448, -121.0890, 1500),
    "whistler": (50.0714, -122.9572, 1850),
}
CANADA_URL = "https://weather.gc.ca/data/forecast/fpcn11.cwvr.html"
USER_AGENT = "PNW-Ski-Intelligence/1.0 (https://github.com/imthil/pnw-ski-intelligence)"
WEATHER_API = "https://api.open-meteo.com/"
WEATHER_CONNECTIONS = BoundedSemaphore(3)
RETRYABLE_HTTP = {500, 502, 503, 504}


def request(url, *, headers=None, body=None, raw=False):
    req = Request(url, data=body, headers={"User-Agent": USER_AGENT, **(headers or {})})
    # Maps, storm guidance, and model metadata share this host during a refresh.
    connection = WEATHER_CONNECTIONS if url.startswith(WEATHER_API) else nullcontext()

    def read():
        try:
            with connection, urlopen(req, timeout=18) as response:
                return response.read().decode("utf-8") if raw else json.load(response)
        except IncompleteRead as error:
            raise ConnectionError("Incomplete feed response") from error

    if body is not None:
        return read()
    host = urlsplit(url).hostname
    for attempt in (1, 2):
        try:
            return read()
        except (URLError, TimeoutError, ConnectionError) as error:
            if isinstance(error, HTTPError):
                reason = f"HTTP {error.code}"
                retryable = error.code in RETRYABLE_HTTP
                error.close()
            else:
                reason = type(error.reason if isinstance(error, URLError) else error).__name__
                retryable = True
            if attempt == 2 or not retryable:
                print(f"{host}: request failed ({reason}).")
                raise
            print(f"{host}: attempt {attempt} failed ({reason}); retrying once.")
            sleep(2)


def percentile(values, fraction):
    ordered = sorted(values)
    index = (len(ordered) - 1) * fraction
    low, high = math.floor(index), math.ceil(index)
    return ordered[low] + (ordered[high] - ordered[low]) * (index - low)


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def member_columns(hourly, variable):
    result = {}
    for key, values in hourly.items():
        match = re.fullmatch(rf"{variable}(?:_member(\d+))?(?:_{MODEL})?", key)
        if match and isinstance(values, list) and len(values) == len(hourly["time"]):
            member = int(match[1] or 0)
            if member in result:
                raise ValueError("Duplicate ensemble member")
            result[member] = values
    return result


def local_hour(day, hour=0, zone=PACIFIC):
    return int(datetime.combine(day, time(hour), zone).timestamp())


def window(start, end, *, accumulation=False):
    # Accumulation timestamps mark the end of the preceding hour.
    offset = HOUR if accumulation else 0
    return range(start + offset, end + offset, HOUR)


def range90(values):
    return [round(percentile(values, fraction)) for fraction in (.1, .9)] if values else None


def probability(flags):
    if len(flags) < MIN_MEMBERS:
        return None
    return {"hits": sum(flags), "members": len(flags)}


class Ensemble:
    def __init__(self, payload):
        hourly = payload["hourly"]
        times = hourly["time"]
        if not times or any(type(t) is not int for t in times) or len(set(times)) != len(times):
            raise ValueError("Invalid ensemble timeline")
        self.index = {t: i for i, t in enumerate(times)}
        self.columns = [member_columns(hourly, variable) for variable in VARIABLES]
        self.members = set.intersection(*(set(field) for field in self.columns[:3]))
        if len(self.members) < MIN_MEMBERS:
            raise ValueError("Too few paired snow, temperature and wind members")

    def values(self, field, member, times):
        series = self.columns[field].get(member)
        if series is None or any(t not in self.index for t in times):
            return None
        values = [series[self.index[t]] for t in times]
        return values if values and all(map(number, values)) else None

    def ski_day(self, day, zone=PACIFIC):
        opening = local_hour(day, 8, zone)
        snow_times = window(opening - 24 * HOUR, opening, accumulation=True)
        ski_hours = window(local_hour(day, 9, zone), local_hour(day, 16, zone))
        snow_totals, temperatures, winds, freezing = [], [], [], []
        powder, favorable = {}, {}
        for member in self.members:
            snow = self.values(0, member, snow_times)
            temp = self.values(1, member, ski_hours)
            wind = self.values(2, member, ski_hours)
            level = self.values(3, member, ski_hours)
            if snow is not None:
                snow_totals.append(sum(snow))
            if temp is not None:
                temperatures.append(max(temp))
            if wind is not None:
                winds.append(max(wind))
            if level is not None:
                freezing.append(median(level))
            if snow is not None and temp is not None:
                powder[member] = sum(snow) >= 15 and max(temp) <= 0
                if wind is not None:
                    favorable[member] = sum(snow) >= 5 and max(temp) <= 2 and max(wind) <= 40
        metrics = {
            "date": day.isoformat(),
            "powder": probability(list(powder.values())),
            "favorable": probability(list(favorable.values())),
            "snow_cm": range90(snow_totals) if len(snow_totals) >= MIN_MEMBERS else None,
            "daytime_high_c": round(median(temperatures)) if len(temperatures) >= MIN_MEMBERS else None,
            "daytime_peak_wind_kmh": round(median(winds)) if len(winds) >= MIN_MEMBERS else None,
            "freezing_m": round(median(freezing)) if len(freezing) >= MIN_MEMBERS else None,
        }
        return metrics, powder, favorable

    def snowfall_window(self, start, end):
        times = window(start, end, accumulation=True)
        totals = []
        for member in self.members:
            values = self.values(0, member, times)
            if values is not None:
                totals.append(sum(values))
        return totals

    def storm(self, start, end):
        best = None
        for first in range(start, end - 11 * HOUR, 3 * HOUR):
            totals = self.snowfall_window(first, first + 12 * HOUR)
            if len(totals) >= MIN_MEMBERS:
                signal = median(totals)
                if signal >= 5 and (best is None or signal > best[0]):
                    best = (signal, first, range90(totals))
        if best is None:
            return None
        return {"start": utc_stamp(best[1]), "end": utc_stamp(best[1] + 12 * HOUR),
                "snow_cm": best[2]}


def utc_stamp(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


def fetch_ensemble(location):
    lat, lon, elevation = location
    query = urlencode({
        "latitude": lat, "longitude": lon, "elevation": elevation,
        "models": MODEL, "hourly": ",".join(VARIABLES),
        "forecast_days": 10, "past_days": 1, "timezone": "GMT", "timeformat": "unixtime",
        "temperature_unit": "celsius", "wind_speed_unit": "kmh",
    })
    return Ensemble(request(f"{API}?{query}"))


def weekend_days(first_day):
    saturday = first_day + timedelta(days=(5 - first_day.weekday()) % 7)
    return saturday, saturday + timedelta(days=1)


def either_day(day_a, day_b):
    return probability([day_a[m] or day_b[m] for m in day_a.keys() & day_b.keys()])


def summarize(ensemble, now, zone=PACIFIC):
    today = now.astimezone(PACIFIC).date()
    tomorrow = today + timedelta(days=1)
    dates = [tomorrow + timedelta(days=i) for i in range(7)]
    weekend = weekend_days(tomorrow)
    selected = set(dates) | set(weekend)
    results = {day: ensemble.ski_day(day, zone) for day in selected}
    first = local_hour(tomorrow, zone=zone)
    last = local_hour(dates[-1] + timedelta(days=1), zone=zone)
    totals = ensemble.snowfall_window(first, last)
    if len(totals) < MIN_MEMBERS or not all(results[day][0]["powder"] for day in dates):
        raise ValueError("Incomplete seven-day ensemble")
    return {
        "fetched_at": now.isoformat(), "days": [results[day][0] for day in dates],
        "snow_cm": range90(totals), "storm": ensemble.storm(first, last),
        "weekend": {
            "dates": [day.isoformat() for day in weekend],
            "powder": either_day(*(results[day][1] for day in weekend)),
            "favorable": either_day(*(results[day][2] for day in weekend)),
        },
    }


def nws_forecast(location):
    lat, lon, _ = location
    headers = {"Accept": "application/geo+json"}
    point = request(f"https://api.weather.gov/points/{lat:.4f},{lon:.4f}", headers=headers)
    url = point["properties"]["forecast"]
    if not url.startswith("https://api.weather.gov/gridpoints/"):
        raise ValueError("Unexpected NWS forecast URL")
    forecast = request(url, headers=headers)["properties"]
    first = forecast["periods"][0]
    return {"issued_at": forecast["updateTime"], "period": first["name"],
            "text": first["detailedForecast"], "valid_until": first["endTime"]}


def canada_forecast():
    document = request(CANADA_URL, raw=True)
    bulletin = unescape(re.sub("<[^>]+>", "", document))
    issue = re.search(r"Environment Canada at .*?\b([A-Za-z]+ \d{1,2} [A-Za-z]+ \d{4})", bulletin)
    wmo = re.search(r"FPCN11 CWVR (\d{2})(\d{2})(\d{2})", bulletin)
    whistler = re.search(r"^[ \t]*Whistler\.[ \t]*\n[ \t]*([^\n]+(?:\n[^\n]+)*)", bulletin, re.M)
    if not issue or not wmo or not whistler:
        raise ValueError("Whistler bulletin format changed")
    local_day = datetime.strptime(issue[1], "%A %d %B %Y").date()
    utc_day = next(day for day in (local_day, local_day + timedelta(days=1)) if day.day == int(wmo[1]))
    issued = datetime.combine(utc_day, time(int(wmo[2]), int(wmo[3])), timezone.utc)
    first_period = re.split(r"\n[ \t]*[A-Za-z][A-Za-z ]+\.\.", whistler[1], maxsplit=1)[0]
    period, _, forecast = " ".join(first_period.split()).partition("..")
    if not forecast:
        raise ValueError("Whistler forecast period missing")
    return {"issued_at": issued.isoformat(), "period": period, "text": forecast}


def as_share(stat):
    return stat["hits"] / stat["members"]


def rank_weekend(resorts, dates):
    comparable = []
    for key, resort in resorts.items():
        source = resort["ensemble"]
        if not source or source.get("retained"):
            continue
        weekend = source["weekend"]
        if weekend["dates"] == dates and weekend["favorable"] and weekend["powder"]:
            comparable.append((key, as_share(weekend["favorable"]), as_share(weekend["powder"])))
    if len(comparable) != len(RESORTS):
        return []
    best = max(row[1:] for row in comparable)
    return [key for key, *scores in comparable if tuple(scores) == best]


def gemini_note(result, fallback):
    key = os.environ.get("GEMINI_API_KEY")
    if not key or not result["weekend_leaders"]:
        return {"kind": "deterministic", "text": fallback}
    # Gemini may rephrase the verified outlook. It cannot supply ranking or forecast values.
    prompt = ("Rewrite this single weather comparison in one brief plain English sentence. "
              "Keep the same resort names, meaning and days. Do not add facts, numbers, "
              f"recommendations, markdown, or links. Comparison: {fallback}")
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"maxOutputTokens": 140, "temperature": 0.2,
                             "thinkingConfig": {"thinkingBudget": 0}},
    }).encode()
    try:
        response = request(
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-lite:generateContent",
            headers={"x-goog-api-key": key, "Content-Type": "application/json"}, body=body)
        note = response["candidates"][0]["content"]["parts"][0]["text"].strip()
        if not 20 <= len(note) <= 240 or re.search(r"[\d<>*\n]|https?:", note):
            raise ValueError("Unexpected Gemini output")
        return {"kind": "gemini", "text": note}
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        print("Optional Gemini summary unavailable; using deterministic text.")
        return {"kind": "deterministic", "text": fallback}


def retained_or_new(task, previous, label):
    try:
        value = task.result()
        return {**value, "retained": False}
    except (OSError, ValueError, KeyError, IndexError, TypeError, StopIteration) as error:
        print(f"{label} unavailable ({type(error).__name__}).")
        return {**previous, "retained": True} if previous else None


def build(now, previous, *, use_gemini=True):
    days = [day.isoformat() for day in weekend_days(now.astimezone(PACIFIC).date() + timedelta(days=1))]
    resorts = {}

    def ensemble_for(key, location):
        ensemble = fetch_ensemble(location)
        zone = VANCOUVER if key == "whistler" else PACIFIC
        return summarize(ensemble, now, zone)

    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs = {
            key: (pool.submit(ensemble_for, key, location),
                  pool.submit(canada_forecast) if key == "whistler" else pool.submit(nws_forecast, location))
            for key, location in RESORTS.items()
        }
        for key, (ensemble, official) in jobs.items():
            old = previous.get("resorts", {}).get(key, {})
            resorts[key] = {
                "ensemble": retained_or_new(ensemble, old.get("ensemble"), f"{key} ensemble"),
                "official": retained_or_new(official, old.get("official"), f"{key} official forecast"),
            }
    leaders = rank_weekend(resorts, days)
    result = {"schema": 2, "attempted_at": now.isoformat(), "weekend_dates": days,
              "weekend_leaders": leaders, "resorts": resorts}
    names = {"crystal": "Crystal Mountain", "stevens": "Stevens Pass", "whistler": "Whistler Blackcomb"}
    if len(leaders) == 1:
        fallback = f"{names[leaders[0]]} leads the weather comparison for this Saturday and Sunday."
    elif leaders:
        fallback = f"{', '.join(names[key] for key in leaders)} share the top weekend weather outlook."
    else:
        fallback = "A weekend comparison requires usable Saturday and Sunday guidance for all three resorts."
    result["note"] = gemini_note(result, fallback) if use_gemini else {"kind": "deterministic", "text": fallback}
    return result


def main():
    previous = json.loads(OUT.read_text()) if OUT.exists() else {}
    result = build(datetime.now(timezone.utc), previous)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUT.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    temporary.replace(OUT)


if __name__ == "__main__":
    main()
