# Generic exchange calendar feed

This folder is designed to be copied into a separate public data-only repository. It contains only generic exchange calendar configuration, generated schedules, and the generator workflow. Do not copy application code, credentials, account data, or production data into that repository.

The generator uses the free MIT-licensed `pandas-market-calendars` rules (and its `exchange-calendars` calendars) to produce venue-specific sessions, local opening and closing times, holidays, early closes, and timezone identifiers. It refreshes each venue independently. A failed venue retains its last good schedule and is marked `stale`; a venue without a prior schedule is marked `unknown`. A partial refresh does not discard successful venue updates.

The schedules are rule-derived reference data and are not a guarantee of live tradability or an exchange notice feed. Consumers must expose per-venue gaps and treat unknown or out-of-range dates as unknown. Exact exchange aliases are included for venue resolution; a region's primary calendar is only a probable fallback.

## Local generation

```sh
python -m pip install -r requirements.txt
python generate.py
```

The output is `data/market-calendars.json` for dates 2024-01-01 through 2030-12-31. The daily GitHub Actions workflow regenerates it and commits the result using the public-repository free Actions allowance.

## License and sources

The generator and this configuration are MIT-licensed. Calendar rules are provided by [`pandas-market-calendars`](https://github.com/rsheftel/pandas_market_calendars) and [`exchange-calendars`](https://github.com/gerrymanoim/exchange_calendars); the generated output attributes `pandas-market-calendars` and the MIT license. Exchange schedules may contain corrections, incomplete future notices, or upstream rule limitations.
