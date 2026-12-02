#!/usr/bin/env python3
"""Generate compact, venue-specific exchange sessions from public calendar rules.

The output contains no company, portfolio, or account data. Each venue is
handled independently: a failed refresh retains its last good calendar and
reports that venue as stale; a missing first calendar is reported as unknown.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
import warnings
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG = ROOT / "markets.json"
DEFAULT_OUTPUT = ROOT / "data" / "market-calendars.json"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def local_time(value: Any, timezone_name: str) -> str:
    return value.tz_convert(timezone_name).strftime("%H:%M")


def orthodox_easter(year: int) -> date:
    # Gregorian date for Orthodox Easter, valid for the feed's 2024–2030 range.
    a, b, c = year % 4, year % 7, year % 19
    d, e = (19 * c + 15) % 30, (2 * a + 4 * b - ((19 * c + 15) % 30) + 34) % 7
    month = (d + e + 114) // 31
    day = (d + e + 114) % 31 + 1
    return date(year, month, day) + timedelta(days=13)


def build_venue(venue: dict[str, Any], start: str, end: str, generated_at: str, calendar_factory: Any) -> dict[str, Any]:
    calendar = calendar_factory(venue["calendar"])
    timezone_name = str(calendar.tz)
    schedule_source = calendar.schedule
    if callable(schedule_source):
        schedule = schedule_source(start_date=start, end_date=end, force_special_times=True)
        open_column, close_column = "market_open", "market_close"
    else:
        schedule = schedule_source.loc[start:end]
        open_column, close_column = "open", "close"
    if schedule.empty or open_column not in schedule.columns or close_column not in schedule.columns:
        raise ValueError("No session schedule returned for the configured coverage range")

    sessions: list[str] = []
    times: list[tuple[str, str]] = []
    athens_whit_mondays = set()
    if venue["calendar"] == "ASEX":
        first_year, last_year = int(start[:4]), int(end[:4])
        athens_whit_mondays = {(orthodox_easter(year) + timedelta(days=50)).isoformat() for year in range(first_year, last_year + 1)}
    for date, row in schedule.iterrows():
        session_date = date.strftime("%Y-%m-%d")
        if venue["calendar"] == "ASEX" and session_date in athens_whit_mondays:
            continue
        sessions.append(session_date)
        times.append((local_time(row[open_column], timezone_name), local_time(row[close_column], timezone_name)))
    regular_open = Counter(pair[0] for pair in times).most_common(1)[0][0]
    regular_close = Counter(pair[1] for pair in times).most_common(1)[0][0]
    overrides = {
        date: {"open": opened, "close": closed}
        for date, (opened, closed) in zip(sessions, times)
        if opened != regular_open or closed != regular_close
    }
    result = {
        "id": venue["id"],
        "region": venue["region"],
        "calendar": venue["calendar"],
        "aliases": venue.get("aliases", []),
        "timezone": timezone_name,
        "regularHours": {"open": regular_open, "close": regular_close},
        "sessions": sessions,
        "overrides": overrides,
        "validFrom": sessions[0],
        "validThrough": sessions[-1],
        "status": "ready",
        "lastSuccessfulUpdate": generated_at,
        "lastAttemptAt": generated_at,
        "gap": None,
    }
    if venue.get("officialSource"):
        result["officialSource"] = venue["officialSource"]
    return result


def read_prior(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) and isinstance(value.get("venues"), dict) else {}
    except (OSError, ValueError):
        return {}


def atomic_write(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, ensure_ascii=False, separators=(",", ":"))
            stream.write("\n")
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def generate(config: dict[str, Any], output: Path, generated_at: str, calendar_factory: Any) -> dict[str, Any]:
    prior = read_prior(output)
    venues: dict[str, dict[str, Any]] = {}
    gaps: list[dict[str, str]] = []
    for item in config["venues"]:
        try:
            venues[item["id"]] = build_venue(item, config["validFrom"], config["validThrough"], generated_at, calendar_factory)
        except Exception as error:  # One broken upstream calendar must not block other venues.
            old = prior.get("venues", {}).get(item["id"])
            reason = re.sub(r"[\r\n\x00-\x1f]", " ", str(error))[:240] or "Calendar generation failed"
            if isinstance(old, dict) and old.get("sessions"):
                venues[item["id"]] = {**old, "status": "stale", "lastAttemptAt": generated_at, "gap": reason}
            else:
                venues[item["id"]] = {
                    "id": item["id"], "region": item["region"], "calendar": item["calendar"],
                    "aliases": item.get("aliases", []), "timezone": None, "regularHours": None,
                    "sessions": [], "overrides": {}, "validFrom": config["validFrom"],
                    "validThrough": config["validThrough"], "status": "unknown",
                    "lastSuccessfulUpdate": None, "lastAttemptAt": generated_at, "gap": reason,
                }
            gaps.append({"venue": item["id"], "region": item["region"], "status": venues[item["id"]]["status"], "reason": reason})

    region_map = {item["code"]: item["primary"] for item in config["regions"]}
    return {
        "schemaVersion": config["schemaVersion"],
        "generatedAt": generated_at,
        "validFrom": config["validFrom"],
        "validThrough": config["validThrough"],
        "source": {"name": config["source"], "url": config["sourceUrl"], "license": "MIT (generator/config), Apache-2.0 (exchange-calendars dependency)"},
        "regionPrimaryVenue": region_map,
        "venues": venues,
        "gaps": gaps,
        "regionCount": len(region_map),
        "venueCount": len(venues),
        "readyVenueCount": sum(venue.get("status") == "ready" for venue in venues.values()),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    try:
        # This warning concerns optional intraday break fields, which this
        # feed intentionally does not export; open/close sessions are used.
        warnings.filterwarnings("ignore", message=r"\['break_start', 'break_end'\].*")
        import pandas_market_calendars as calendars
        import exchange_calendars as exchange_calendars
    except ImportError as error:
        raise SystemExit("Install the pinned free dependencies in requirements.txt first") from error
    def calendar_factory(name: str):
        if name == "ASEX":
            return exchange_calendars.get_calendar(name, start=config["validFrom"], end=config["validThrough"])
        return calendars.get_calendar(name)

    output = generate(config, args.output, utc_now(), calendar_factory)
    atomic_write(args.output, output)
    print(f"Updated {args.output}: {output['readyVenueCount']}/{output['venueCount']} venues ready; {len(output['gaps'])} venue gaps")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

