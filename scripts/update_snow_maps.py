"""Publish one daily, key-free gridded snow snapshot per resort."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import math
from urllib.error import HTTPError
from urllib.parse import urlencode

from scripts.update_forecast import HOUR, RESORTS, ROOT, number, request, utc_stamp


OUT = ROOT / "data/snow-maps.json"
API = "https://api.open-meteo.com/v1/forecast"
RADIUS = 3
LOCAL_MODELS = {
    "crystal": ("ncep_rrfs_conus", "NOAA RRFS CONUS", 3),
    "stevens": ("ncep_rrfs_conus", "NOAA RRFS CONUS", 3),
    "whistler": ("cmc_gem_hrdps", "ECCC HRDPS", 2.5),
}
FALLBACK = ("ncep_gfs013", "NOAA GFS Global (coarser fallback)", 13)


def sampling_grid(lat, lon, km):
    dlat = km / 111.32
    dlon = km / (111.32 * math.cos(math.radians(lat)))
    points = [(round(lat + row * dlat, 5), round(lon + col * dlon, 5))
              for row in range(RADIUS, -RADIUS - 1, -1)
              for col in range(-RADIUS, RADIUS + 1)]
    return points, [dlat / 2, dlon / 2]


def cell_values(location, start):
    hourly = location["hourly"]
    units = location["hourly_units"]
    if units.get("snowfall") != "cm" or units.get("snow_depth") != "m":
        raise ValueError("Unexpected snow units")
    index = {hour: i for i, hour in enumerate(hourly["time"])}
    snow, depth = hourly["snowfall"], hourly["snow_depth"]
    hours = range(start + HOUR, start + 25 * HOUR, HOUR)
    values = [snow[index[t]] if t in index else None for t in hours]
    new_snow = round(sum(values)) if all(number(v) and v >= 0 for v in values) else None
    initial_depth = depth[index[start]] if start in index else None
    depth_cm = round(initial_depth * 100) if number(initial_depth) and initial_depth >= 0 else None
    return new_snow, depth_cm


def fetch_grid(center, model, now):
    model_id, name, km = model
    points, half = sampling_grid(*center, km)
    parameters = {
        "latitude": ",".join(str(lat) for lat, _ in points),
        "longitude": ",".join(str(lon) for _, lon in points),
        "models": model_id,
        "elevation": ",".join(["nan"] * len(points)),
        "cell_selection": "nearest",
        "hourly": "snowfall,snow_depth",
        "forecast_days": 3,
        "timezone": "GMT",
        "timeformat": "unixtime",
    }
    results = request(f"{API}?{urlencode(parameters)}")
    if not isinstance(results, list) or len(results) != len(points):
        raise ValueError("Incomplete map grid")
    start = int(now.timestamp()) // HOUR * HOUR
    cells = [[lat, lon, *cell_values(location, start)] for (lat, lon), location in zip(points, results)]
    minimum = (len(cells) + 1) // 2
    if any(sum(cell[column] is not None for cell in cells) < minimum for column in (2, 3)):
        raise ValueError("Insufficient coverage for one or both snow layers")
    return {
        "model": name,
        "spacing_km": km,
        "center": center,
        "half": half,
        "fetched_at": now.isoformat(),
        "from": utc_stamp(start),
        "to": utc_stamp(start + 24 * HOUR),
        "cells": cells,
        "retained": False,
    }


def fetch_resort(key, now, prior):
    center = RESORTS[key][:2]
    for model in (LOCAL_MODELS[key], FALLBACK):
        try:
            result = fetch_grid(center, model, now)
            print(f"{key} snow map: {result['model']} ({len(result['cells'])} samples).")
            return result
        except (OSError, KeyError, IndexError, TypeError, ValueError) as error:
            reason = f"HTTP {error.code}" if isinstance(error, HTTPError) else type(error).__name__
            print(f"{key} snow map: {model[0]} unavailable ({reason}).")
    return {**prior, "retained": True} if prior else None


def build(now, previous):
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {key: pool.submit(fetch_resort, key, now, previous.get("resorts", {}).get(key))
                for key in RESORTS}
        return {"schema": 1, "attempted_at": now.isoformat(),
                "resorts": {key: job.result() for key, job in jobs.items()}}


def main():
    previous = json.loads(OUT.read_text()) if OUT.exists() else {}
    data = build(datetime.now(timezone.utc), previous)
    temporary = OUT.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, separators=(",", ":")) + "\n")
    temporary.replace(OUT)


if __name__ == "__main__":
    main()
