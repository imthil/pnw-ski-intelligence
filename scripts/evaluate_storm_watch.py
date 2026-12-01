#!/usr/bin/env python3
"""Score archived shadow forecasts against independently verified snow intervals."""
import argparse
import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from statistics import mean

from scripts.update_forecast import RESORTS
from scripts.update_storm_watch import bounded


def aware(value):
    timestamp = datetime.fromisoformat(value)
    if timestamp.tzinfo is None:
        raise ValueError("Verified observation times require a time zone")
    return timestamp.astimezone(timezone.utc)


def verified_observations(stream):
    verified = {}
    for row in csv.DictReader(stream):
        resort, start, end = row["resort"], aware(row["start_at"]), aware(row["end_at"])
        depth = float(row["new_snow_cm"])
        if resort not in RESORTS or end - start != timedelta(hours=24) or not bounded(depth, 0, 250) or not row["source"].strip():
            raise ValueError("Each observation needs a resort, source, valid depth, and exact 24-hour interval")
        key = resort, start, end
        if key in verified:
            raise ValueError("Duplicate verification interval")
        verified[key] = depth
    return verified


def score(archive, observations):
    chosen = {}
    for case in archive["forecast_cases"]:
        resort = case["resort"]
        start, end, issued = (aware(case[key]) for key in ("start_at", "end_at", "issued_at"))
        key = resort, start, end
        lead = (end - issued).total_seconds() / 3600
        if key not in observations or issued > start or not 24 <= lead <= 48:
            continue
        bin_start = 24 if lead < 36 else 36
        group = resort, bin_start
        # Use one issue per verification interval and lead bin, nearest its middle.
        distance = abs(lead - (bin_start + 6))
        slot = group, start, end
        if slot not in chosen or distance < chosen[slot][0]:
            chosen[slot] = distance, case, observations[key]
    reports = []
    for resort, lead in sorted({group for group, _, _ in chosen}):
        pairs = [(case, observed) for (group, _, _), (_, case, observed) in chosen.items() if group == (resort, lead)]
        reports.append({"resort": resort, "lead_hours": [lead, lead + 12], "n": len(pairs),
                        "shifted": sum(case["shift_h"] != 0 for case, _ in pairs),
                        "gfs_mae_cm": round(mean(abs(case["gfs_cm"] - observed) for case, observed in pairs), 2),
                        "trial_mae_cm": round(mean(abs(case["trial_cm"] - observed) for case, observed in pairs), 2)})
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("observations", type=Path, help="CSV of verified 24-hour observations with source attribution")
    args = parser.parse_args()
    archive = json.loads(args.archive.read_text(encoding="utf-8"))
    with args.observations.open(encoding="utf-8", newline="") as stream:
        observed = verified_observations(stream)
    print(json.dumps(score(archive, observed), indent=2))


if __name__ == "__main__":
    main()
