#!/usr/bin/env python3
"""Publish open lifts and downhill runs from the resorts' public reports."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from scripts.update_forecast import request
from scripts.update_roads import iso_time, snapshot

OUT = Path(__file__).resolve().parents[1] / "data/terrain.json"
CRYSTAL_FEED = "https://mtnpowder.com/feed/"
VAIL_PAGES = {
    "stevens": (17, "https://www.stevenspass.com/the-mountain/mountain-conditions/lift-and-terrain-status.aspx"),
    "whistler": (19, "https://www.whistlerblackcomb.com/the-mountain/mountain-conditions/terrain-and-lift-status.aspx"),
}
VAIL_GRADES = {"DoubleBlack": "double_black", "Black": "black", "Blue": "blue", "Green": "green"}
CRYSTAL_GRADES = {"DoubleBlackDiamond": "double_black", "BlackDiamond": "black",
                  "BlueSquare": "blue", "GreenCircle": "green"}
VAIL_FEED = re.compile(r"\bFR\.TerrainStatusFeed\s*=\s*(?=\{)")


def by_id(rows):
    return {row["Id"]: row for row in rows}.values()


def summarize(lifts, trails, reported_at, *, closed=False):
    if reported_at is None:
        raise ValueError("Resort report has no timestamp")
    open_lifts = None
    if lifts or closed:
        open_lifts = {
            "open": sorted((name for name, status in lifts if status == "open" and not closed), key=str.casefold),
            "scheduled": sum(status == "scheduled" and not closed for _, status in lifts),
        }
    runs = None
    if trails or closed:
        runs = {grade: [] for grade in VAIL_GRADES.values()}
        for name, grade, is_open in trails:
            if type(is_open) is not bool:
                raise ValueError("Unrecognized trail status")
            if is_open and not closed:
                runs[grade].append(name)
        for names in runs.values():
            names.sort(key=str.casefold)
    return {"reported_at": reported_at, "closed": closed, "lifts": open_lifts, "runs": runs}


def parse_vail(document, resort_id):
    matches = list(VAIL_FEED.finditer(document))
    if not matches:
        raise ValueError("Missing resort terrain board")
    # The trail component supplies the same feed with readable lift status and an ISO date.
    feed, _ = json.JSONDecoder().raw_decode(document, matches[-1].end())
    if feed["ResortId"] != resort_id or feed["IsSuccessful"] is not True:
        raise ValueError("Unsuccessful or wrong resort feed")
    areas = feed["GroomingAreas"]
    lift_rows = by_id([*feed["Lifts"], *(lift for area in areas for lift in area["Lifts"])])
    trail_rows = by_id(row for area in areas for row in area["Trails"])
    lifts = [(row["Name"], row["Status"].lower()) for row in lift_rows]
    trails = [(row["Name"], VAIL_GRADES[row["Difficulty"]], row["IsOpen"]) for row in trail_rows
              if row["TrailType"] == "Skiing" and row["Difficulty"] in VAIL_GRADES]
    return summarize(lifts, trails, iso_time(feed["Date"]))


def parse_crystal(feed):
    resorts = [resort for resort in feed["Resorts"] if resort["Name"] == "Crystal Mountain"]
    if len(resorts) != 1:
        raise ValueError("Missing Crystal Mountain winter report")
    resort = resorts[0]
    areas = resort["MountainAreas"]
    lift_rows = by_id(row for area in areas for row in area["Lifts"] if area["Name"] != "Activities")
    trail_rows = by_id(row for area in areas for row in area["Trails"])
    lifts = [(row["Name"], row["StatusEnglish"].lower()) for row in lift_rows]
    trails = [(row["Name"], CRYSTAL_GRADES[row["TrailIcon"]], row["StatusEnglish"].lower() == "open")
              for row in trail_rows if row["TrailIcon"] in CRYSTAL_GRADES and row.get("Nordic") != "Yes"]
    return summarize(lifts, trails, iso_time(resort["LastUpdate"]), closed=resort["OperatingStatus"] == "Closed")


def fetch_vail(resort_id, url):
    return parse_vail(request(url, headers={"Accept": "text/html"}, raw=True), resort_id)


def fetch_crystal():
    return parse_crystal(request(CRYSTAL_FEED))


def build(now, previous):
    reports = {}
    with ThreadPoolExecutor(max_workers=3) as executor:
        tasks = {"crystal": executor.submit(fetch_crystal)}
        tasks.update({key: executor.submit(fetch_vail, *source) for key, source in VAIL_PAGES.items()})
        for key, task in tasks.items():
            try:
                result = task.result()
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                print(f"{key} terrain report unavailable ({type(error).__name__}).")
                result = None
            reports[key] = snapshot(result, previous.get("resorts", {}).get(key), now)
    return {"schema": 1, "resorts": reports}


def main():
    previous = json.loads(OUT.read_text()) if OUT.exists() else {}
    result = build(datetime.now(timezone.utc), previous)
    temporary = OUT.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(OUT)
    available = sum(report is not None and not report["retained"] for report in result["resorts"].values())
    print(f"Checked public lift and run reports for {available}/{len(result['resorts'])} resorts.")


if __name__ == "__main__":
    main()
