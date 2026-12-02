"""Refresh every live source for one shared dashboard snapshot."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json

from scripts import update_forecast as forecast
from scripts import update_roads as roads
from scripts import update_snow_depth as snow_depth
from scripts import update_snow_maps as snow_maps
from scripts import update_storm_watch as storm_watch
from scripts import update_terrain as terrain


MODELS = (
    ("ensemble-api", "ncep_gefs025", "GFS Ensemble 0.25°"),
    ("ensemble-api", "ncep_gefs05", "GFS Ensemble 0.5°"),
    ("api", "ncep_gfs013", "GFS 0.11°"),
    ("api", "ncep_gfs025", "GFS pressure fields 0.25°"),
    ("api", "ncep_rrfs_conus", "RRFS CONUS"),
    ("api", "cmc_gem_hrdps", "HRDPS"),
)
HOURLY_LIMIT = 2.5
SCHEDULE_WINDOW = timedelta(minutes=50)


def previous(path):
    try:
        snapshot = json.loads(path.read_text(encoding="utf-8"))
        return snapshot if isinstance(snapshot, dict) else {}
    except (OSError, ValueError):
        return {}


def model_release(host, key, name):
    release = {"name": name}
    try:
        data = forecast.request(f"https://{host}.open-meteo.com/data/{key}/static/meta.json")
        run = data["last_run_initialisation_time"]
        available = data["last_run_availability_time"]
        if not all(forecast.number(value) and value > 0 for value in (run, available)) or available < run:
            raise ValueError("Invalid model release times")
        release.update(run_at=forecast.utc_stamp(run), available_at=forecast.utc_stamp(available))
    except (OSError, TypeError, KeyError, ValueError, OverflowError) as error:
        print(f"Model release metadata unavailable for {key} ({type(error).__name__}).")
    return release


def model_releases():
    with ThreadPoolExecutor(max_workers=len(MODELS)) as pool:
        jobs = [pool.submit(model_release, *model) for model in MODELS]
        return [job.result() for job in jobs]


def timestamp(value):
    try:
        value = datetime.fromisoformat(value)
        return value if value.tzinfo is not None else None
    except (TypeError, ValueError):
        return None


def recent(report, field, now, hours):
    if not report or report.get("retained"):
        return False
    time = timestamp(report.get(field))
    return bool(time and now - timedelta(hours=hours) <= time <= now + timedelta(minutes=10))


def still_valid(report, field, now):
    end = timestamp(report.get(field))
    return bool(end and end > now)


def published_recent(now):
    url = f"{storm_watch.PUBLIC_DATA}dashboard.json?check={int(now.timestamp())}"
    try:
        snapshot = forecast.request(url)
    except (OSError, ValueError) as error:
        print(f"Published snapshot could not be checked ({type(error).__name__}). Refresh needed.")
        return False
    if not isinstance(snapshot, dict) or snapshot.get("schema") != 1:
        print("Published snapshot is missing or unsupported. Refresh needed.")
        return False
    checked = timestamp(snapshot.get("checked_at"))
    if checked is None or checked > now + timedelta(minutes=1):
        print("Published snapshot has an invalid check time. Refresh needed.")
        return False
    fresh = now - checked < SCHEDULE_WINDOW
    decision = "Skip this scheduled check" if fresh else "Refresh needed"
    print(f"Published snapshot checked at {checked.isoformat()}. {decision}.")
    return fresh


def coverage(name, checks):
    return {"name": name, "current": sum(bool(check) for check in checks), "total": len(checks)}


def source_health(sources, now):
    weather = sources["forecast.json"]["resorts"]
    maps = sources["snow-maps.json"]["resorts"]
    depth = sources["snow-depth.json"]["resorts"]
    operations = sources["terrain.json"]["resorts"]
    watch = sources["storm-watch.json"]
    driving = sources["roads.json"]
    coast = {buoy["id"]: buoy for report in watch["resorts"].values() for buoy in report["buoys"]}
    keys = forecast.RESORTS
    agency = [weather.get(key, {}).get("official") or {} for key in keys]
    current_agency = [recent(report, "issued_at", now, 24)
                      and (not report.get("valid_until") or still_valid(report, "valid_until", now)) for report in agency]
    current_terrain = [recent(operations.get(key), "checked_at", now, HOURLY_LIMIT)
                       and recent(operations[key], "reported_at", now, 24)
                       and (operations[key].get("lifts") is not None or operations[key].get("runs") is not None) for key in keys]
    current_passes = [recent(report, "checked_at", now, HOURLY_LIMIT)
                      and (not report.get("reported_at") or recent(report, "reported_at", now, 12))
                      for report in (driving["passes"].get(key) for key in roads.PASSES)]
    return [
        coverage("Ensemble forecasts", [recent(weather.get(key, {}).get("ensemble"), "fetched_at", now, HOURLY_LIMIT) for key in keys]),
        coverage("Official weather", current_agency),
        coverage("Snow maps", [recent(maps.get(key), "fetched_at", now, HOURLY_LIMIT) and still_valid(maps[key], "to", now) for key in keys]),
        coverage("Storm outlooks", [watch["resorts"].get(key, {}).get("outlook", {}).get("grade") in {"good", "mixed", "poor"} for key in keys]),
        coverage("Offshore buoys", [coast.get(key, {}).get("fresh") for key in storm_watch.STATIONS]),
        coverage("Measured snow depth", [not depth.get(key, {}).get("retained") and recent(depth.get(key, {}).get("latest"), "at", now, 36) for key in keys]),
        coverage("Lifts and runs", current_terrain),
        coverage("Driving reports", [*current_passes, recent(driving.get("whistler"), "checked_at", now, HOURLY_LIMIT)]),
    ]


def build(now):
    epoch = int(now.timestamp())
    with ThreadPoolExecutor(max_workers=8) as pool:
        jobs = {
            "forecast.json": pool.submit(forecast.build, now, previous(forecast.OUT), use_gemini=now.hour == 13),
            "snow-maps.json": pool.submit(snow_maps.build, now, previous(snow_maps.OUT)),
            "roads.json": pool.submit(roads.build, now, previous(roads.OUT)),
            "terrain.json": pool.submit(terrain.build, now, previous(terrain.OUT)),
            "snow-depth.json": pool.submit(lambda: snow_depth.build(now, snow_depth.load_previous())),
        }
        watch = pool.submit(storm_watch.build, epoch)
        archive = pool.submit(storm_watch.load_verification)
        releases = pool.submit(model_releases)
        sources = {name: job.result() for name, job in jobs.items()}
        sources["storm-watch.json"], candidates = watch.result()
        batch = {"schema": 1, "checked_at": now.isoformat(), "sources": sources,
                 "health": source_health(sources, now), "model_releases": releases.result()}
        return batch, storm_watch.verification(epoch, archive.result(), candidates, sources["snow-depth.json"])


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--check-published", action="store_true",
                        help="Exit successfully when the published snapshot was checked within 50 minutes")
    args = parser.parse_args()
    now = datetime.now(timezone.utc).replace(microsecond=0)
    if args.check_published:
        return 0 if published_recent(now) else 1
    batch, archive = build(now)
    for name, data in batch["sources"].items():
        storm_watch.write_snapshot(name, data)
    storm_watch.write_snapshot(storm_watch.VERIFICATION, archive)
    storm_watch.write_snapshot("dashboard.json", batch)
    print(f"Dashboard check {batch['checked_at']}")
    for row in batch["health"]:
        print(f"{row['name']}: {row['current']}/{row['total']} current")


if __name__ == "__main__":
    raise SystemExit(main())
