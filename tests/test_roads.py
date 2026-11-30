from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import unittest

from scripts import update_roads as roads


NOW = datetime(2026, 11, 30, 5, tzinfo=timezone.utc)


def pass_feature(name, reported_at=None):
    return {"attributes": {
        "PassName": name, "DisplayDate": reported_at,
        "RoadCondition": "Snow and slush.", "Weather": "Light snow",
        "TravelDirection1": "Eastbound", "PublicMessage1": "Traction tires required",
        "TravelDirection2": "Westbound", "PublicMessage2": None,
    }}


def event(event_id, road="Highway 99", status="ACTIVE", state="CLOSED", severity="MAJOR"):
    return f"""
    <event>
      <id>drivebc.ca/{event_id}</id><status>{status}</status>
      <event_type>INCIDENT</event_type><severity>{severity}</severity>
      <description>Check posted timing for this event.</description>
      <updated>2026-11-29T12:00:00-07:00</updated>
      <roads><road><name>{road}</name><state>{state}</state></road></roads>
    </event>
    """


class RoadTests(unittest.TestCase):
    def test_pass_report_keeps_separate_approaches_and_direction(self):
        data = {"features": [
            pass_feature(roads.PASSES["chinook"], int(NOW.timestamp() * 1000)),
            pass_feature(roads.PASSES["crystal"]),
            pass_feature("Unrelated Pass"),
        ]}
        result = roads.parse_passes(data)
        self.assertEqual(set(result), {"crystal", "chinook"})
        self.assertIsNone(result["crystal"]["reported_at"])
        self.assertEqual(result["chinook"]["reported_at"], NOW.isoformat())
        self.assertEqual(result["crystal"]["restrictions"], [
            {"direction": "Eastbound", "text": "Traction tires required"},
            {"direction": "Westbound", "text": None},
        ])

    def test_invalid_open511_and_arcgis_payloads_cannot_become_empty_road_reports(self):
        with self.assertRaises(ValueError):
            roads.parse_passes({"error": {"message": "invalid request"}})
        with self.assertRaises(ValueError):
            roads.parse_drivebc("<html><body>Service unavailable</body></html>")

    def test_drivebc_closure_and_route_filter(self):
        document = "<open511><events>" + "".join((
            event("one"), event("two", road="Highway 1"), event("three", status="ARCHIVED"),
            event("four", state="ALL_LANES_OPEN"),
        )) + '</events><pagination><link rel="next" href="/events?offset=50"/></pagination></open511>'
        notices, next_page, seen = roads.parse_drivebc(document)
        self.assertEqual(len(notices), 2)
        self.assertEqual(seen, 4)
        self.assertTrue(next_page)
        self.assertTrue(notices[0]["closure"])
        self.assertFalse(notices[1]["closure"])
        self.assertEqual(notices[0]["updated_at"], "2026-11-29T19:00:00+00:00")

    def test_drivebc_follows_pagination_and_prioritizes_closure(self):
        first = '<open511><events>' + event("one", state="ALL_LANES_OPEN") + (
            '</events><pagination><link rel="next" href="/events?offset=50"/></pagination></open511>')
        second = "<open511><events>" + event("two", severity="MINOR") + "</events></open511>"
        with patch.object(roads, "request", side_effect=[first, second]) as request:
            result = roads.fetch_drivebc()
        self.assertIn("offset=50", request.call_args_list[1].args[0])
        self.assertEqual([notice["id"] for notice in result["events"]], ["drivebc.ca/two", "drivebc.ca/one"])

    def test_refresh_failure_retains_old_source_clock_and_empty_result_stays_valid(self):
        last = (NOW - timedelta(hours=1)).isoformat()
        old = {"passes": {"crystal": {"checked_at": last, "reported_at": None}}}
        with (patch.object(roads, "fetch_passes", side_effect=OSError),
              patch.object(roads, "fetch_drivebc", return_value={"events": []})):
            result = roads.build(NOW, old)
        self.assertEqual(result["passes"]["crystal"]["checked_at"], last)
        self.assertTrue(result["passes"]["crystal"]["retained"])
        self.assertIsNone(result["passes"]["stevens"])
        self.assertFalse(result["whistler"]["retained"])
        self.assertEqual(result["whistler"]["events"], [])


if __name__ == "__main__":
    unittest.main()
