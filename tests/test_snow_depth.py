from datetime import datetime, timedelta, timezone
import json
import unittest

from scripts.update_snow_depth import (
    STATIONS, make_report, parse_nwac, parse_whistler_archive, parse_whistler_report,
)


NOW = datetime(2026, 11, 30, 5, tzinfo=timezone.utc)


class MeasuredSnowDepthTests(unittest.TestCase):
    def test_reads_only_selected_metric_depth_and_keeps_zero(self):
        field = "nwac:27_snow_depth"
        metric = {"columns": [{"key": field, "unit": "cm"}], "rows": [
            {"timestamp": int((NOW - timedelta(hours=offset)).timestamp() * 1000),
             "values": {field: value, "nwac:54_snow_depth": 75, f"{field}_24h": 25}}
            for offset, value in enumerate([43, 687, None, 0, -1])
        ]}
        chunk = [1, f'42:[{{"metric":{json.dumps(metric)}}}]']
        source = f"<script>self.__next_f.push({json.dumps(chunk)})</script>"
        self.assertEqual(parse_nwac(source, "nwac:27"), [(NOW, 43), (NOW - timedelta(hours=3), 0)])
        with self.assertRaises(ValueError):
            parse_nwac(source, "nwac:54")

    def test_whistler_uses_base_depth_and_keeps_report_time(self):
        feed = {"BaseDepth": {"Centimeters": "92"}, "SevenDaySnowfall": {"Centimeters": "100"},
                "LastUpdatedText": "Updated November 29, 2026 at 2:03 PM PST"}
        source = f"<script>FR.snowReportData = {json.dumps(feed)};</script>"
        self.assertEqual(parse_whistler_report(source), (datetime(2026, 11, 29, 22, 3, tzinfo=timezone.utc), 92))

    def test_archive_uses_base_column_and_resolves_new_year(self):
        def row(label, value):
            return (f"<div class='dayData'>{label}</div><div class='snowData'>50</div>"
                    f"<div class='baseData'>{value}<span class='units'>cm</span></div>")

        document = row("Jan 2", 100) + row("Jan 1", "") + row("Dec 26", 50) + row("Feb 1", 20)
        self.assertEqual(parse_whistler_archive(document, datetime(2027, 1, 2).date()),
                         {"2027-01-02": 100, "2026-12-26": 50})

    def test_seven_day_change_only_uses_matching_date(self):
        station = STATIONS["crystal"]
        prior = {"history": [["2026-11-21", 50], ["2026-11-22", 0], ["2026-11-29", 44]]}
        current = make_report(station, prior, [(NOW, 40)], {"2026-11-29": 80}, NOW)
        self.assertEqual(current["change_7d_cm"], 40)
        self.assertEqual(current["history"][-1], ("2026-11-29", 40))
        self.assertFalse(current["retained"])
        gap = make_report(station, {}, [(NOW, 40)], {"2026-11-21": 20}, NOW)
        self.assertIsNone(gap["change_7d_cm"])

    def test_keeps_newer_retained_reading_and_rolls_season(self):
        date_now = datetime(2026, 10, 2, 18, tzinfo=timezone.utc)
        station = STATIONS["stevens"]
        latest = {"at": date_now.isoformat(), "cm": 32}
        prior = {"latest": latest, "history": [["2026-09-30", 12], ["2026-10-02", 32]]}
        report = make_report(station, prior, [(date_now - timedelta(days=1), 25)], {}, date_now)
        self.assertTrue(report["retained"])
        self.assertEqual(report["latest"], latest)
        self.assertEqual(report["history"], [("2026-10-01", 25), ("2026-10-02", 32)])
