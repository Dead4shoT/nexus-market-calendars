import importlib.util
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "generate.py"
SPEC = importlib.util.spec_from_file_location("calendar_generator", MODULE_PATH)
generator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(generator)


class FakeTime:
    def __init__(self, value):
        self.value = value

    def tz_convert(self, _timezone):
        return self

    def strftime(self, _format):
        return self.value


class FakeDate:
    def __init__(self, value):
        self.value = value

    def strftime(self, _format):
        return self.value


class FakeSchedule:
    empty = False
    columns = {"market_open", "market_close"}

    def iterrows(self):
        return iter([
            (FakeDate("2026-11-25"), {"market_open": FakeTime("09:30"), "market_close": FakeTime("16:00")}),
            (FakeDate("2026-11-27"), {"market_open": FakeTime("09:30"), "market_close": FakeTime("13:00")}),
        ])


class FakeCalendar:
    tz = "America/New_York"

    def schedule(self, **_kwargs):
        return FakeSchedule()


class FakeExchangeSchedule:
    empty = False
    columns = {"open", "close"}

    @property
    def loc(self):
        return self

    def __getitem__(self, _date_range):
        return self

    def iterrows(self):
        return iter([
            (FakeDate("2026-11-25"), {"open": FakeTime("10:00"), "close": FakeTime("17:20")}),
            (FakeDate("2026-11-26"), {"open": FakeTime("10:00"), "close": FakeTime("17:20")}),
        ])


class FakeExchangeCalendar:
    tz = "Europe/Athens"
    schedule = FakeExchangeSchedule()


class FakeWhitMondaySchedule:
    empty = False
    columns = {"open", "close"}

    @property
    def loc(self):
        return self

    def __getitem__(self, _date_range):
        return self

    def iterrows(self):
        return iter([
            (FakeDate("2027-06-18"), {"open": FakeTime("10:00"), "close": FakeTime("17:20")}),
            (FakeDate("2027-06-21"), {"open": FakeTime("10:00"), "close": FakeTime("17:20")}),
            (FakeDate("2027-06-22"), {"open": FakeTime("10:00"), "close": FakeTime("17:20")}),
        ])


class FakeWhitMondayCalendar:
    tz = "Europe/Athens"
    schedule = FakeWhitMondaySchedule()


class CalendarFeedGeneratorTest(unittest.TestCase):
    def test_all_35_regions_are_configured_and_venue_keys_are_unique(self):
        config = json.loads(generator.DEFAULT_CONFIG.read_text(encoding="utf-8"))
        self.assertEqual(len(config["regions"]), 35)
        self.assertEqual(len({item["code"] for item in config["regions"]}), 35)
        self.assertEqual(len({item["id"] for item in config["venues"]}), len(config["venues"]))
        athens = next(item for item in config["venues"] if item["id"] == "ASEX")
        self.assertEqual(athens["officialSource"], "https://athens.euronext.com/en/trade/trading-model/calendar?page=1")

    def test_early_close_is_encoded_as_per_venue_override(self):
        venue = {"id": "XNYS", "region": "us", "calendar": "NYSE", "aliases": ["NYSE"]}
        result = generator.build_venue(venue, "2026-11-25", "2026-11-27", "2026-11-27T00:00:00Z", lambda _name: FakeCalendar())
        self.assertEqual(result["sessions"], ["2026-11-25", "2026-11-27"])
        self.assertEqual(result["regularHours"], {"open": "09:30", "close": "16:00"})
        self.assertEqual(result["overrides"]["2026-11-27"]["close"], "13:00")

    def test_athens_exchange_calendar_schedule_uses_local_times_and_official_reference(self):
        venue = {"id": "ASEX", "region": "gr", "calendar": "ASEX", "aliases": ["ATHEX"], "officialSource": "https://athens.euronext.com/en/trade/trading-model/calendar?page=1"}
        result = generator.build_venue(venue, "2026-11-25", "2026-11-27", "2026-11-27T00:00:00Z", lambda _name: FakeExchangeCalendar())
        self.assertEqual(result["timezone"], "Europe/Athens")
        self.assertEqual(result["regularHours"], {"open": "10:00", "close": "17:20"})
        self.assertEqual(result["sessions"], ["2026-11-25", "2026-11-26"])
        self.assertEqual(result["officialSource"], venue["officialSource"])

    def test_athens_official_orthodox_whit_monday_is_not_a_trading_session(self):
        venue = {"id": "ASEX", "region": "gr", "calendar": "ASEX", "aliases": ["ATHEX"]}
        result = generator.build_venue(venue, "2027-06-18", "2027-06-22", "2026-12-02T00:00:00Z", lambda _name: FakeWhitMondayCalendar())
        self.assertEqual(result["sessions"], ["2027-06-18", "2027-06-22"])
        self.assertEqual(generator.orthodox_easter(2027).isoformat(), "2027-05-02")

    @unittest.skipUnless(importlib.util.find_spec("exchange_calendars"), "Install the pinned dependencies to exercise the real ASEX rules")
    def test_pinned_exchange_calendars_aseX_rules_are_constructible(self):
        import exchange_calendars
        venue = {"id": "ASEX", "region": "gr", "calendar": "ASEX", "aliases": ["ATHEX"], "officialSource": "https://athens.euronext.com/en/trade/trading-model/calendar?page=1"}
        calendar = exchange_calendars.get_calendar("ASEX", start="2026-11-25", end="2026-11-27")
        result = generator.build_venue(venue, "2026-11-25", "2026-11-27", "2026-11-27T00:00:00Z", lambda _name: calendar)
        self.assertEqual(result["timezone"], "Europe/Athens")
        self.assertEqual(result["regularHours"], {"open": "10:00", "close": "17:20"})
        self.assertEqual(result["status"], "ready")
        whit_monday_calendar = exchange_calendars.get_calendar("ASEX", start="2027-06-18", end="2027-06-22")
        whit_monday_result = generator.build_venue(venue, "2027-06-18", "2027-06-22", "2026-12-02T00:00:00Z", lambda _name: whit_monday_calendar)
        self.assertNotIn("2027-06-21", whit_monday_result["sessions"])

    def test_single_market_failure_keeps_last_good_and_reports_unknown_without_history(self):
        old = {"id": "XPAR", "region": "fr", "calendar": "XPAR", "aliases": ["Paris"], "timezone": "Europe/Paris", "regularHours": {"open": "09:00", "close": "17:30"}, "sessions": ["2026-11-26"], "overrides": {}, "validFrom": "2026-11-26", "validThrough": "2026-11-26", "status": "ready", "lastSuccessfulUpdate": "2026-11-26T00:00:00Z"}
        old_jse = {**old, "id": "XWBO", "region": "at", "calendar": "XWBO"}
        config = {"schemaVersion": 1, "validFrom": "2024-01-01", "validThrough": "2030-12-31", "source": "test", "sourceUrl": "https://example.test", "regions": [{"code": "fr", "primary": "XPAR"}], "venues": [{"id": "XPAR", "region": "fr", "calendar": "XPAR"}, {"id": "XWBO", "region": "at", "calendar": "XWBO"}, {"id": "ASEX", "region": "gr", "calendar": "ASEX"}]}
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "market-calendars.json"
            output.write_text(json.dumps({"venues": {"XPAR": old, "XWBO": old_jse}}), encoding="utf-8")
            def factory(name):
                if name in {"ASEX", "XWBO"}:
                    raise RuntimeError("missing exchange rules")
                return FakeCalendar()
            result = generator.generate(config, output, "2026-11-27T00:00:00Z", factory)
        self.assertEqual(result["venues"]["XPAR"]["status"], "ready")
        self.assertEqual(result["venues"]["ASEX"]["status"], "unknown")
        self.assertEqual(result["venues"]["XWBO"]["status"], "stale")
        self.assertEqual(result["venues"]["XWBO"]["sessions"], old_jse["sessions"])
        self.assertEqual(result["venues"]["XWBO"]["lastSuccessfulUpdate"], old_jse["lastSuccessfulUpdate"])
        self.assertEqual([gap["venue"] for gap in result["gaps"]], ["XWBO", "ASEX"])
        self.assertEqual(result["readyVenueCount"], 1)


if __name__ == "__main__":
    unittest.main()

