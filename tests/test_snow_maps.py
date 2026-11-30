from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch
import unittest

from scripts import update_snow_maps as maps


NOW = datetime(2026, 11, 30, 4, 26, tzinfo=timezone.utc)
START = int(NOW.timestamp()) // maps.HOUR * maps.HOUR


def location():
    return {
        "hourly_units": {"snowfall": "cm", "snow_depth": "m"},
        "hourly": {
            "time": [START + i * maps.HOUR for i in range(25)],
            "snowfall": [14] + [.5] * 24,
            "snow_depth": [.83] + [1.02] * 24,
        },
    }


class SnowMapTests(unittest.TestCase):
    def test_new_snow_excludes_preceding_hour_and_depth_uses_start(self):
        self.assertEqual(maps.cell_values(location(), START), (12, 83))

    def test_missing_accumulation_hour_does_not_become_zero(self):
        point = location()
        point["hourly"]["snowfall"][8] = None
        self.assertEqual(maps.cell_values(point, START), (None, 83))

    def test_zero_and_missing_depth_are_distinct(self):
        point = location()
        point["hourly"]["snow_depth"][0] = 0
        self.assertEqual(maps.cell_values(point, START), (12, 0))
        point["hourly"]["snow_depth"][0] = None
        self.assertEqual(maps.cell_values(point, START), (12, None))

    def test_each_grid_has_exact_center_and_declared_timestamps(self):
        for key, (lat, lon, _) in maps.RESORTS.items():
            with self.subTest(key=key), patch.object(maps, "request", return_value=[location()] * 49) as req:
                result = maps.fetch_grid((lat, lon), maps.LOCAL_MODELS[key], NOW)
                self.assertEqual(len(result["cells"]), 49)
                self.assertEqual(result["cells"][24], [lat, lon, 12, 83])
                self.assertEqual(result["from"], "2026-11-30T04:00:00+00:00")
                self.assertEqual(result["to"], "2026-12-01T04:00:00+00:00")
                query = parse_qs(urlparse(req.call_args.args[0]).query)
                self.assertEqual(query["models"], [maps.LOCAL_MODELS[key][0]])
                self.assertEqual(query["elevation"][0].split(","), ["nan"] * 49)

    def test_unavailable_regional_model_uses_labeled_fallback(self):
        with patch.object(maps, "request", side_effect=[OSError, [location()] * 49]):
            report = maps.fetch_resort("whistler", NOW, None)
        self.assertEqual(report["model"], maps.FALLBACK[1])
        self.assertEqual(report["spacing_km"], 13)

    def test_unavailable_feeds_retain_previous_time_or_show_unavailable(self):
        previous = {"resorts": {"crystal": {"fetched_at": "2026-11-29T13:17:00+00:00"}}}
        with patch.object(maps, "request", side_effect=OSError):
            report = maps.build(NOW, previous)
        self.assertTrue(report["resorts"]["crystal"]["retained"])
        self.assertEqual(report["resorts"]["crystal"]["fetched_at"], "2026-11-29T13:17:00+00:00")
        self.assertIsNone(report["resorts"]["whistler"])


if __name__ == "__main__":
    unittest.main()
