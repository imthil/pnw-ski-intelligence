from datetime import datetime, timezone
from io import StringIO
import unittest

from scripts.evaluate_storm_watch import score, verified_observations
from scripts.update_storm_watch import (
    HOUR, merge_verification, moisture_transport, mountain_window, outcome_candidate, parse_buoy, snow_outlook, stamp,
    timing_match,
)


ISSUE = int(datetime(2026, 12, 1, 4, 17, tzinfo=timezone.utc).timestamp())
TOP = ISSUE // HOUR * HOUR


def trough(center, step=HOUR, pressure=980, direction=265):
    return {center + offset * step: (pressure + abs(offset), 7, direction, center + offset * step)
            for offset in range(-3, 4)}


class PacificStormWatchTests(unittest.TestCase):
    def test_buoy_uses_observed_hours_and_skips_fills_and_future_records(self):
        text = ("#YY MM DD hh mm WDIR WSPD PRES\n#yr mo dy hr mn degT m/s hPa\n"
                "2026 12 01 05 00 250 8 998.1\n"
                "2026 12 01 04 13 250 8 999.3\n"
                "2026 12 01 04 08 250 6 999.2\n"
                "2026 12 01 03 00 MM MM 999.1\n"
                "2026 12 01 02 00 250 8 MM\n")
        rows = parse_buoy(text, ISSUE)
        self.assertEqual(rows[TOP], (999.2, 6, 250, TOP + 8 * 60))
        self.assertEqual(rows[TOP - HOUR][:3], (999.1, None, None))
        self.assertEqual(len(rows), 2)

    def test_timing_uses_earlier_same_station_run_and_a_confirmed_trough(self):
        center = TOP - 5 * HOUR
        rows = trough(center)
        model = trough(center + 4 * HOUR)
        run = TOP - 24 * HOUR
        self.assertEqual(timing_match(rows, model, run, ISSUE),
                         {"observed_at": stamp(center), "expected_at": stamp(center + 4 * HOUR), "offset_h": -4})
        self.assertIsNone(timing_match(rows, model, center - HOUR, ISSUE))
        self.assertIsNone(timing_match(trough(center, direction=100), model, run, ISSUE))
        del rows[center + 3 * HOUR]
        self.assertIsNone(timing_match(rows, model, run, ISSUE))

    def test_ambiguous_archived_passages_are_unmatched(self):
        center = TOP - 7 * HOUR
        expected = {**trough(center - 4 * HOUR), **trough(center + 4 * HOUR)}
        self.assertIsNone(timing_match(trough(center), expected, TOP - 24 * HOUR, ISSUE))

    def test_moisture_transport_sign_and_missing_levels(self):
        positive = moisture_transport((5, 85, 15, 270) * 3)
        negative = moisture_transport((5, 85, 15, 90) * 3)
        self.assertGreater(positive, 0)
        self.assertAlmostEqual(-positive, negative)
        self.assertIsNone(moisture_transport((None, 85, 15, 270) * 3))

    def test_mountain_window_uses_precipitation_and_freezing_level(self):
        rows = {TOP + i * HOUR: (1 if 7 <= i <= 18 else 0, .5, 900 + 10 * i) for i in range(1, 49)}
        self.assertEqual(mountain_window(rows, ISSUE), {"state": "wet", "start_at": stamp(TOP + 6 * HOUR),
                                                        "end_at": stamp(TOP + 18 * HOUR), "freezing_m": [970, 1080],
                                                        "snow_cm": 6})
        self.assertEqual(mountain_window({}, ISSUE), {"state": "unavailable"})

    def test_fresh_snow_rating_handles_elevation_light_snow_and_missing_data(self):
        wet = {"state": "wet", "snow_cm": 5, "freezing_m": [1000, 1300]}
        self.assertEqual(snow_outlook(wet, 1500), {"grade": "good", "reason": "cold_snow"})
        self.assertEqual(snow_outlook(wet, 1450), {"grade": "mixed", "reason": "near_freezing"})
        self.assertEqual(snow_outlook({**wet, "snow_cm": 3}, 1500)["reason"], "modest_snow")
        self.assertEqual(snow_outlook({**wet, "freezing_m": None}, 1500)["reason"], "missing_freezing")
        self.assertEqual(snow_outlook({**wet, "snow_cm": 1.9}, 1500)["grade"], "poor")
        self.assertEqual(snow_outlook({**wet, "snow_cm": None}, 1500)["grade"], "unavailable")
        self.assertEqual(snow_outlook({"state": "quiet"}, 1500), {"grade": "poor", "reason": "quiet"})

    def test_shadow_shift_is_separate_from_baseline_and_cached_once_per_issue_bucket(self):
        rows = {TOP + i * HOUR: (0, 1 if i == 37 else 0, 1200) for i in range(-6, 57)}
        candidate = outcome_candidate("crystal", rows, -3, ISSUE)
        self.assertEqual(candidate["gfs_cm"], 0)
        self.assertEqual(candidate["trial_cm"], 1)
        replacement = {**candidate, "issued_at": stamp(ISSUE + HOUR), "trial_cm": 3}
        initial = merge_verification({}, [candidate], [], ISSUE)
        self.assertEqual(merge_verification(initial, [replacement], [], ISSUE + HOUR)["forecast_cases"], [candidate])

    def test_evaluation_matches_exact_observed_intervals(self):
        case = {"resort": "whistler", "issued_at": "2026-12-01T09:00:00Z", "start_at": "2026-12-01T16:00:00Z",
                "end_at": "2026-12-02T16:00:00Z", "gfs_cm": 8, "trial_cm": 17, "shift_h": -3}
        csv = StringIO("resort,start_at,end_at,new_snow_cm,source\n"
                       "whistler,2026-12-01T08:00:00-08:00,2026-12-02T08:00:00-08:00,15,Official snow plot\n")
        self.assertEqual(score({"forecast_cases": [case]}, verified_observations(csv)),
                         [{"resort": "whistler", "lead_hours": [24, 36], "n": 1, "shifted": 1,
                           "gfs_mae_cm": 7, "trial_mae_cm": 2}])
        self.assertEqual(score({"forecast_cases": [case]}, {}), [])
