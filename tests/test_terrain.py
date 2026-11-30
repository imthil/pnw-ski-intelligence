import json
from datetime import datetime, timezone
import unittest
from unittest.mock import patch

from scripts.update_terrain import build, parse_crystal, parse_vail


STAMP = "2026-11-29T09:00:00-08:00"


def vail_page(lifts=(), trails=(), resort_id=19):
    feed = {"Date": STAMP, "ResortId": resort_id, "IsSuccessful": True, "Lifts": list(lifts),
            "GroomingAreas": [{"Lifts": list(lifts), "Trails": list(trails)}]}
    return '<script>FR.TerrainStatusFeed = {"Date":"numeric status copy"};</script>\n' + (
        f"<script>FR.TerrainStatusFeed = {json.dumps(feed)};</script>")


class TerrainTests(unittest.TestCase):
    def test_vail_open_counts_exclude_holds_scheduled_lifts_and_nordic(self):
        lifts = [{"Id": i, "Name": name, "Status": status} for i, (name, status) in enumerate([
            ("Express", "Open"), ("Gondola", "Scheduled"), ("Chair", "OnHold"), ("Carpet", "Closed"),
        ])]
        trails = [{"Id": i, "Name": name, "Difficulty": grade, "IsOpen": opened, "TrailType": kind}
                  for i, (name, grade, opened, kind) in enumerate([
                      ("Easy Way", "Green", True, "Skiing"), ("Cruiser", "Blue", True, "Skiing"),
                      ("Bowl", "Black", False, "Skiing"), ("Chute", "DoubleBlack", True, "Skiing"),
                      ("Nordic Loop", "Green", True, "Nordic"), ("Park", "TerrainPark", True, "Skiing"),
                  ])]
        report = parse_vail(vail_page(lifts, [*trails, trails[0]]), 19)
        self.assertEqual(report["lifts"], {"open": ["Express"], "scheduled": 1})
        self.assertEqual(report["runs"], {"double_black": ["Chute"], "black": [],
                                         "blue": ["Cruiser"], "green": ["Easy Way"]})
        self.assertEqual(report["reported_at"], "2026-11-29T17:00:00+00:00")

    def test_empty_vail_board_is_unreported(self):
        report = parse_vail(vail_page(resort_id=17), 17)
        self.assertIsNone(report["lifts"])
        self.assertIsNone(report["runs"])
        with self.assertRaises(ValueError):
            parse_vail(vail_page(resort_id=17), 19)

    def test_crystal_uses_winter_run_icons_and_resort_closure(self):
        lift = {"Id": 1, "Name": "Express", "StatusEnglish": "open"}
        scenic = {"Id": 2, "Name": "Scenic Gondola", "StatusEnglish": "open"}
        runs = [{"Id": index, "Name": grade, "TrailIcon": grade, "StatusEnglish": "open"}
                for index, grade in enumerate(("DoubleBlackDiamond", "BlackDiamond", "BlueSquare", "GreenCircle"))]
        winter = {"Name": "Crystal Mountain", "LastUpdate": STAMP, "OperatingStatus": "Open",
                  "MountainAreas": [{"Name": "Frontside", "Lifts": [lift], "Trails": runs},
                                    {"Name": "Activities", "Lifts": [scenic], "Trails": []}]}
        feed = {"Resorts": [{"Name": "Crystal Mountain Summer"}, winter]}
        report = parse_crystal(feed)
        self.assertEqual(report["lifts"]["open"], ["Express"])
        self.assertEqual(report["runs"], {"double_black": ["DoubleBlackDiamond"], "black": ["BlackDiamond"],
                                         "blue": ["BlueSquare"], "green": ["GreenCircle"]})
        winter["OperatingStatus"] = "Closed"
        report = parse_crystal(feed)
        self.assertTrue(report["closed"])
        self.assertEqual(report["lifts"]["open"], [])
        self.assertTrue(all(not names for names in report["runs"].values()))

    def test_failed_source_retains_its_own_timestamp_and_status(self):
        prior = {"checked_at": "2026-11-29T17:00:00+00:00", "lifts": {"open": ["Chair"]}}
        now = datetime(2026, 11, 29, 18, tzinfo=timezone.utc)
        empty = parse_vail(vail_page(), 19)
        with patch("scripts.update_terrain.fetch_crystal", side_effect=OSError), patch(
                "scripts.update_terrain.fetch_vail", return_value=empty):
            reports = build(now, {"resorts": {"crystal": prior}})["resorts"]
        self.assertEqual(reports["crystal"], {**prior, "retained": True})
        self.assertEqual(reports["whistler"]["checked_at"], now.isoformat())
        self.assertFalse(reports["whistler"]["retained"])
