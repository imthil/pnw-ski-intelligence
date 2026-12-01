from datetime import datetime, timedelta, timezone
from io import BytesIO
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from scripts import refresh_dashboard as refresh


class DashboardRefreshTests(unittest.TestCase):
    now = datetime(2026, 11, 30, 20, 17, tzinfo=timezone.utc)

    def test_one_check_feeds_every_source_and_the_verification_archive(self):
        with (
            patch.object(refresh.forecast, "build", return_value={"resorts": {}}) as forecast,
            patch.object(refresh.snow_maps, "build", return_value={"resorts": {}}) as maps,
            patch.object(refresh.roads, "build", return_value={"passes": {}}) as roads,
            patch.object(refresh.terrain, "build", return_value={"resorts": {}}) as terrain,
            patch.object(refresh.snow_depth, "load_previous", return_value={"history": "previous"}),
            patch.object(refresh.snow_depth, "build", return_value={"resorts": {}}) as depth,
            patch.object(refresh.storm_watch, "build", return_value=({"resorts": {}}, ["forecast case"])) as watch,
            patch.object(refresh.storm_watch, "load_verification", return_value={"archive": "previous"}),
            patch.object(refresh.storm_watch, "verification", return_value={"archive": "new"}) as verify,
            patch.object(refresh, "previous", return_value={}),
            patch.object(refresh, "model_releases", return_value=[{"name": "GFS"}]),
        ):
            batch, archive = refresh.build(self.now)

        forecast.assert_called_once_with(self.now, {}, use_gemini=False)
        for source in (maps, roads, terrain):
            source.assert_called_once_with(self.now, {})
        depth.assert_called_once_with(self.now, {"history": "previous"})
        epoch = int(self.now.timestamp())
        watch.assert_called_once_with(epoch)
        verify.assert_called_once_with(epoch, {"archive": "previous"}, ["forecast case"], batch["sources"]["snow-depth.json"])
        self.assertEqual(batch["checked_at"], self.now.isoformat())
        self.assertEqual(len(batch["sources"]), 6)
        self.assertEqual(batch["model_releases"], [{"name": "GFS"}])
        self.assertEqual(archive, {"archive": "new"})

    def test_coverage_distinguishes_fresh_checks_from_retained_and_older_reports(self):
        now = self.now.isoformat()
        yesterday = (self.now - timedelta(days=1, minutes=1)).isoformat()
        sources = {
            "forecast.json": {"resorts": {
                "crystal": {"ensemble": {"fetched_at": now}, "official": {"issued_at": now, "valid_until": now}},
                "stevens": {"ensemble": {"fetched_at": now, "retained": True}},
                "whistler": {"official": {"issued_at": now}},
            }},
            "snow-maps.json": {"resorts": {"crystal": {"fetched_at": now, "to": now}}},
            "snow-depth.json": {"resorts": {
                "crystal": {"latest": {"at": yesterday}},
                "stevens": {"latest": {"at": now}, "retained": True},
            }},
            "terrain.json": {"resorts": {
                "crystal": {"checked_at": now, "reported_at": now, "runs": {}},
                "stevens": {"checked_at": yesterday, "reported_at": now, "runs": {}},
                "whistler": {"checked_at": now, "reported_at": now, "runs": None},
            }},
            "storm-watch.json": {"resorts": {
                "crystal": {"outlook": {"grade": "poor"}, "buoys": [{"id": "46041", "fresh": True}]},
            }},
            "roads.json": {"passes": {
                "crystal": {"checked_at": now},
                "stevens": {"checked_at": now, "reported_at": yesterday},
            }, "whistler": {"checked_at": now, "retained": True}},
        }
        coverage = {row["name"]: (row["current"], row["total"]) for row in refresh.source_health(sources, self.now)}
        self.assertEqual(coverage, {
            "Ensemble forecasts": (1, 3), "Official weather": (1, 3), "Snow maps": (0, 3),
            "Storm outlooks": (1, 3), "Offshore buoys": (1, 4), "Measured snow depth": (1, 3),
            "Lifts and runs": (1, 3), "Driving reports": (1, 4),
        })

    def test_model_times_come_from_provider_metadata(self):
        with patch.object(refresh.forecast, "request", return_value={
            "last_run_initialisation_time": 1_700_000_000, "last_run_availability_time": 1_700_003_600,
        }):
            self.assertEqual(refresh.model_release("api", "ncep_gfs013", "GFS"), {
                "name": "GFS", "run_at": "2023-11-14T22:13:20+00:00", "available_at": "2023-11-14T23:13:20+00:00",
            })

    def test_open_meteo_retries_connection_failures_and_respects_rate_limits(self):
        url = "https://api.open-meteo.com/v1/forecast"
        with (
            patch.object(refresh.forecast, "urlopen", side_effect=[URLError(TimeoutError()), BytesIO(b'{"ok":true}')]) as open_url,
            patch.object(refresh.forecast, "sleep"),
        ):
            self.assertEqual(refresh.forecast.request(url), {"ok": True})
            self.assertEqual(open_url.call_count, 2)
        with patch.object(refresh.forecast, "urlopen", side_effect=HTTPError(url, 429, "Rate limited", {}, None)) as open_url:
            with self.assertRaises(HTTPError):
                refresh.forecast.request(url)
            self.assertEqual(open_url.call_count, 1)
