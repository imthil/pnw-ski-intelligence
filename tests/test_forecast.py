from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
import json
import unittest

from scripts import update_forecast as forecast


DAY = date(2027, 3, 4)
RUN = datetime(2027, 3, 3, 14, tzinfo=timezone.utc)


def payload(snow=lambda member: 1, temperature=lambda member: -2, wind=lambda member: 20):
    start = forecast.local_hour(DAY - timedelta(days=2))
    end = forecast.local_hour(DAY + timedelta(days=10))
    times = list(range(start, end, forecast.HOUR))
    hourly = {"time": times}
    for member in range(31):
        suffix = "" if member == 0 else f"_member{member:02d}"
        hourly[f"snowfall{suffix}"] = [snow(member)] * len(times)
    # Reverse insertion order so pairing by positions produces the wrong answer.
    for member in reversed(range(31)):
        suffix = "" if member == 0 else f"_member{member:02d}"
        hourly[f"temperature_2m{suffix}"] = [temperature(member)] * len(times)
        hourly[f"wind_speed_10m{suffix}"] = [wind(member)] * len(times)
    return {"hourly": hourly}


class ForecastTests(unittest.TestCase):
    def test_pairs_member_ids_and_counts_events(self):
        data = payload(snow=lambda m: int(m < 15), temperature=lambda m: -2 if m < 10 else 1,
                       wind=lambda m: 20 if m < 13 else 50)
        result, _, _ = forecast.Ensemble(data).ski_day(DAY)
        self.assertEqual(result["powder"], {"hits": 10, "members": 31})
        self.assertEqual(result["favorable"], {"hits": 13, "members": 31})
        self.assertEqual(result["snow_cm"], [0, 24])
        self.assertIsNone(result["freezing_m"])

    def test_missing_hour_is_not_counted_as_zero(self):
        data = payload()
        hourly = data["hourly"]
        opening = hourly["time"].index(forecast.local_hour(DAY, 8))
        hourly["snowfall_member01"][opening] = None
        result, _, _ = forecast.Ensemble(data).ski_day(DAY)
        self.assertEqual(result["powder"], {"hits": 30, "members": 30})
        for member in range(2, 13):
            hourly[f"snowfall_member{member:02d}"][opening] = None
        result, _, _ = forecast.Ensemble(data).ski_day(DAY)
        self.assertIsNone(result["powder"])
        self.assertIsNone(result["snow_cm"])

    def test_weekend_or_uses_same_member_on_both_days(self):
        saturday = {m: m < 10 for m in range(30)}
        sunday = {m: 10 <= m < 15 for m in range(1, 31)}
        self.assertEqual(forecast.either_day(saturday, sunday), {"hits": 14, "members": 29})
        self.assertEqual(forecast.weekend_days(DAY), (date(2027, 3, 6), date(2027, 3, 7)))

    def test_dry_week_has_no_storm_and_trip_enters_range(self):
        result = forecast.summarize(forecast.Ensemble(payload(snow=lambda m: 0)), RUN)
        self.assertIsNone(result["storm"])
        self.assertEqual(result["snow_cm"], [0, 0])
        self.assertEqual(len(result["days"]), 7)
        self.assertEqual([d["date"] for d in result["trip_days"]], [d.isoformat() for d in forecast.TRIP])

    def test_storm_requires_accumulation_and_uses_member_range(self):
        result = forecast.summarize(forecast.Ensemble(payload()), RUN)
        self.assertEqual(result["storm"]["snow_cm"], [12, 12])
        self.assertEqual(result["snow_cm"], [168, 168])

    def test_retained_data_does_not_get_new_timestamp_or_rank(self):
        previous = {"resorts": {"crystal": {"ensemble": {"fetched_at": "2027-03-01T13:00:00Z"},
                                            "official": {"issued_at": "2027-03-01T09:00:00Z"}}}}
        with (patch.object(forecast, "fetch_ensemble", side_effect=OSError),
              patch.object(forecast, "nws_forecast", side_effect=OSError),
              patch.object(forecast, "canada_forecast", side_effect=OSError)):
            result = forecast.build(RUN, previous)
        retained = result["resorts"]["crystal"]
        self.assertTrue(retained["ensemble"]["retained"])
        self.assertEqual(retained["ensemble"]["fetched_at"], "2027-03-01T13:00:00Z")
        self.assertEqual(retained["official"]["issued_at"], "2027-03-01T09:00:00Z")
        self.assertIsNone(result["resorts"]["whistler"]["ensemble"])
        self.assertEqual(result["weekend_leaders"], [])
        self.assertEqual(result["note"]["kind"], "deterministic")

    def test_canadian_bulletin_matches_whistler_and_wmo_time(self):
        bulletin = """<pre>
    FPCN11 CWVR 292300
    Forecasts for the south coast of British Columbia issued by
    Environment Canada at 4:00 p.m. PCT Sunday 29 November 2026 for
    tonight Monday and Monday night.

    Whistler.
    Tonight..Cloudy. Periods of rain beginning this evening.
     Low plus 1.
    Monday..Periods of rain ending early in the morning.

    Sunshine Coast.
    Tonight..Cloudy.
    </pre>"""
        with patch.object(forecast, "request", return_value=bulletin):
            result = forecast.canada_forecast()
        self.assertEqual(result, {"issued_at": "2026-11-29T23:00:00+00:00", "period": "Tonight",
                                  "text": "Cloudy. Periods of rain beginning this evening. Low plus 1."})

    def test_empty_seed_contains_no_invented_weather(self):
        seed = json.loads((Path(__file__).resolve().parents[1] / "data/forecast.json").read_text())
        self.assertEqual(seed["schema"], 2)
        if seed["attempted_at"] is None:
            self.assertEqual(seed["resorts"], {})
            self.assertEqual(seed["weekend_leaders"], [])


if __name__ == "__main__":
    unittest.main()
