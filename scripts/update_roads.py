#!/usr/bin/env python3
"""Snapshot official approach-road reports for GitHub Pages."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
from urllib.parse import urlencode
from xml.etree import ElementTree

from scripts.update_forecast import request

OUT = Path(__file__).resolve().parents[1] / "data/roads.json"
WSDOT = ("https://data.wsdot.wa.gov/arcgis/rest/services/TravelInformation/"
         "TravelInfoMtPassReports/FeatureServer/0/query")
PASSES = {
    "crystal": "Crystal to Greenwater SR 410",
    "chinook": "Chinook Pass SR 410",
    "stevens": "Stevens Pass US 2",
}
DRIVEBC = "https://api.open511.gov.bc.ca/events"
SEA_TO_SKY = "-123.35,49.33,-122.89,50.14"
PAGE_SIZE = 50


def clean(value):
    return " ".join(value.split()) if isinstance(value, str) and value.strip() else None


def epoch_millis(value):
    if not isinstance(value, (int, float)) or value <= 0:
        return None
    return datetime.fromtimestamp(value / 1000, timezone.utc).isoformat()


def parse_passes(payload):
    if payload.get("error") or payload.get("exceededTransferLimit"):
        raise ValueError("Incomplete WSDOT feed")
    attributes_by_name = {}
    for feature in payload["features"]:
        attributes = feature["attributes"]
        attributes_by_name[attributes["PassName"]] = attributes
    reports = {}
    for key, name in PASSES.items():
        if name not in attributes_by_name:
            continue
        attrs = attributes_by_name[name]
        restrictions = []
        for position in (1, 2):
            direction = clean(attrs[f"TravelDirection{position}"])
            if direction:
                restrictions.append({
                    "direction": direction,
                    "text": clean(attrs[f"PublicMessage{position}"]),
                })
        surface = clean(attrs["RoadCondition"])
        weather = clean(attrs["Weather"])
        if surface or weather or any(item["text"] for item in restrictions):
            reports[key] = {
                "reported_at": epoch_millis(attrs["DisplayDate"]),
                "surface": surface,
                "weather": weather,
                "restrictions": restrictions,
            }
    return reports


def fetch_passes():
    names = ", ".join(f"'{name}'" for name in PASSES.values())
    query = urlencode({
        "where": f"PassName IN ({names})",
        "outFields": ("PassName,DisplayDate,RoadCondition,Weather,"
                      "TravelDirection1,PublicMessage1,TravelDirection2,PublicMessage2"),
        "returnGeometry": "false",
        "f": "json",
    })
    return parse_passes(request(f"{WSDOT}?{query}"))


def iso_time(value):
    if value:
        try:
            timestamp = datetime.fromisoformat(value)
            if timestamp.tzinfo is not None:
                return timestamp.astimezone(timezone.utc).isoformat()
        except ValueError:
            pass
    return None


def parse_drivebc(document):
    root = ElementTree.fromstring(document)
    listing = root.find("events")
    if root.tag != "open511" or listing is None:
        raise ValueError("DriveBC event list unavailable")
    events = []
    for event in listing.findall("event"):
        if event.findtext("status") != "ACTIVE":
            continue
        roads = [road for road in event.findall("roads/road")
                 if road.findtext("name") == "Highway 99"]
        if not roads:
            continue
        description = clean(event.findtext("description")) or clean(event.findtext("headline"))
        event_id = event.findtext("id")
        if not event_id or not description:
            raise ValueError("DriveBC event details missing")
        events.append({
            "id": event_id,
            "type": event.findtext("event_type", "ADVISORY"),
            "severity": event.findtext("severity", "UNKNOWN"),
            "description": description,
            "updated_at": iso_time(event.findtext("updated")),
            "closure": any(road.findtext("state") in {"CLOSED", "ALL_LANES_CLOSED"} for road in roads),
        })
    next_page = root.find("pagination/next_url") is not None or any(
        link.get("rel") == "next" for link in root.findall(".//link"))
    return events, next_page, len(listing.findall("event"))


def fetch_drivebc():
    by_id = {}
    offset = 0
    for _ in range(5):
        query = urlencode({
            "status": "ACTIVE",
            "road_name": "Highway 99",
            "bbox": SEA_TO_SKY,
            "limit": PAGE_SIZE,
            "offset": offset,
        })
        document = request(f"{DRIVEBC}?{query}", headers={"Accept": "application/xml"}, raw=True)
        events, next_page, seen = parse_drivebc(document)
        by_id.update((event["id"], event) for event in events)
        if not next_page and seen < PAGE_SIZE:
            return {"events": sorted(by_id.values(), key=event_priority, reverse=True)}
        offset += PAGE_SIZE
    raise ValueError("DriveBC results exceeded pagination limit")


def event_priority(event):
    severity = {"MAJOR": 3, "MODERATE": 2, "MINOR": 1}.get(event["severity"], 0)
    return event["closure"], severity, event["updated_at"] or ""


def snapshot(report, previous, now):
    if report is not None:
        return {**report, "checked_at": now.isoformat(), "retained": False}
    return {**previous, "retained": True} if previous else None


def safe_source(task, source, fallback):
    try:
        return task.result()
    except (OSError, ValueError, KeyError, TypeError, OverflowError, ElementTree.ParseError) as error:
        print(f"{source} road feed unavailable ({type(error).__name__}).")
        return fallback


def build(now, previous):
    with ThreadPoolExecutor(max_workers=2) as executor:
        wsdot = executor.submit(fetch_passes)
        drivebc = executor.submit(fetch_drivebc)
        current = safe_source(wsdot, "WSDOT", {})
        bc = safe_source(drivebc, "DriveBC", None)
    prior_passes = previous.get("passes", {})
    return {
        "schema": 1,
        "attempted_at": now.isoformat(),
        "passes": {key: snapshot(current.get(key), prior_passes.get(key), now) for key in PASSES},
        "whistler": snapshot(bc, previous.get("whistler"), now),
    }


def main():
    previous = json.loads(OUT.read_text()) if OUT.exists() else {}
    result = build(datetime.now(timezone.utc), previous)
    temporary = OUT.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    temporary.replace(OUT)
    pass_count = sum(bool(report and not report["retained"]) for report in result["passes"].values())
    bc = result["whistler"]
    bc_status = f"{len(bc['events'])} posted events" if bc and not bc["retained"] else "no new report"
    print(f"Road refresh: {pass_count}/{len(PASSES)} WSDOT pass reports. DriveBC: {bc_status}.")


if __name__ == "__main__":
    main()
