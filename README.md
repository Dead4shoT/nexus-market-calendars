# Generic exchange calendar feed

This folder is designed to be copied into a separate public data-only repository. It contains only generic exchange calendar configuration, generated schedules, and the generator workflow. Do not copy application code, credentials, account data, or production data into that repository.

The generator uses the free `pandas-market-calendars` and `exchange-calendars` libraries to produce venue-specific sessions, local opening and closing times, holidays, early closes, and timezone identifiers. `pandas` is pinned to 2.3.3 because the pinned `exchange-calendars` Athens Orthodox Easter offset is not compatible with pandas 3.x. Athens (`ASEX`) is read directly from the `exchange-calendars` implementation because the `pandas-market-calendars` wrapper does not implement that calendar. Its Orthodox Whit Monday closure is additionally calculated from Orthodox Easter because the pinned library leaves that session open, contrary to Euronext Athens's published calendar. Euronext Athens publishes the authoritative annual calendar [on its trading-calendar page](https://athens.euronext.com/en/trade/trading-model/calendar?page=1); the published 2027 calendar is [available as a free PDF](https://athens.euronext.com/sites/default/files/2025-09/Trading_Calendar_2027.pdf). The public PDF is the reference for exchange-specific holiday changes; the generated rule-based feed is not a live notice service.

The generator refreshes each venue independently. A failed venue retains its last good schedule and is marked `stale`; a venue without a prior schedule is marked `unknown`. A partial refresh does not discard successful venue updates.

The schedules are rule-derived reference data and are not a guarantee of live tradability or an exchange notice feed. Consumers must expose per-venue gaps and treat unknown or out-of-range dates as unknown. Exact exchange aliases are included for venue resolution; a region's primary calendar is only a probable fallback.

## Local generation

```sh
python -m pip install -r requirements.txt
python generate.py
```

The output is `data/market-calendars.json` for dates 2024-01-01 through 2030-12-31. The daily GitHub Actions workflow regenerates it and commits the result using the public-repository free Actions allowance.

## License and sources

The generator and this configuration are MIT-licensed. Calendar rules are provided by [`pandas-market-calendars`](https://github.com/rsheftel/pandas_market_calendars) (MIT) and [`exchange-calendars`](https://github.com/gerrymanoim/exchange_calendars) (Apache-2.0). Exchange schedules may contain corrections, incomplete future notices, or upstream rule limitations.

## Schedule reliability and missed runs

The GitHub Actions workflow checks at 00:17, 06:17, 12:17, and 18:17 UTC. Scheduled runs only install dependencies and regenerate the feed when its `generatedAt` is at least 20 hours old; this gives the workflow several catch-up chances per day without doing four full builds. Manual dispatch and relevant pushes always run the checks and generator. Runs are serialized, and the next scheduled check retries after a missed or failed run.

Operational record: the review on 2026-12-02 found no scheduled run on 2026-12-01. The workflow previously had only one daily trigger, so that missed run left the feed stale until a later success. To recover, open **Actions → Update generic exchange calendars → Run workflow** and check the latest successful run plus `generatedAt` in `data/market-calendars.json`. In a public repository GitHub may disable scheduled workflows after 60 days without repository activity; if the workflow is disabled, re-enable it in Actions before dispatching a catch-up run.

