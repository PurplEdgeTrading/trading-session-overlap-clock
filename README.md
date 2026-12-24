# Trading Session & Overlap Clock

**Live demo:** https://purpledgetrading.github.io/trading-session-overlap-clock/
**By:** [PURPLEDGE TECHNOLOGIES LTD (PurplEdge)](https://purpledge.io) · [GitHub](https://github.com/PurplEdgeTrading) · MIT License

> **Educational & analytical market-hours tool only — not investment advice, investment marketing, or portfolio management.**
>
> **כלי שעות שוק לימודי ואנליטי בלבד — אינו מהווה ייעוץ השקעות, שיווק השקעות או ניהול תיקי השקעות.**

A live clock that shows which major market sessions are open right now, when the session overlaps happen in **your** time zone, and how long until each session opens or closes. Every session is defined in its own exchange time zone, so daylight-saving changes are applied automatically, including the few weeks each spring and autumn when the US and Europe change clocks on different dates.

## What it covers

| Session | Typical hours (exchange local time) |
|---|---|
| **Sydney** | Mon–Fri 07:00–16:00 `Australia/Sydney` |
| **Tokyo** | Mon–Fri 09:00–18:00 `Asia/Tokyo` |
| **London** | Mon–Fri 08:00–17:00 `Europe/London` |
| **New York** | Mon–Fri 08:00–17:00 `America/New_York` |
| **CME Futures RTH** | Mon–Fri 08:30–15:00 `America/Chicago` (09:30–16:00 ET), equity index futures |
| **CME Futures ETH** | Sun 17:00 – Fri 16:00 `America/Chicago` outside RTH, daily break 16:00–17:00 CT |
| **London–New York Overlap** | While London and New York are both open |
| **Tokyo–London Overlap** | While Tokyo and London are both open |

Typical overlap windows in UTC:

| Period | London–New York | Tokyo–London |
|---|---|---|
| Northern winter | 13:00–17:00 | 08:00–09:00 |
| Northern summer | 12:00–16:00 | 07:00–09:00 |
| US on DST, UK not yet (mid-March) / UK back on GMT, US not yet (late Oct) | 12:00–17:00 | 08:00–09:00 |

Hours are typical approximations. **Exchange holidays, early closes and venue-specific schedules are not modeled.** Always confirm with the venue.

## Files

| File | What it is |
|---|---|
| `index.html` | Self-contained bilingual (English / עברית) web app: live 24-hour SVG session timeline with a moving current-time needle, countdown cards for every session and overlap, and a time zone selector (your local zone, Asia/Jerusalem, America/New_York, UTC and more). No external requests, no cookies, no trackers. |
| `session_clock.py` | The same session engine in pure Python 3 (standard library only: `zoneinfo`, `datetime`). Library + CLI with `--json`. |
| `test_session_clock.py` | `unittest` suite: every session, both overlaps, weekends, DST transitions, time zone conversions, CLI output and the exact disclaimers. |
| `LICENSE` | MIT, © 2026 PURPLEDGE TECHNOLOGIES LTD. |

## Use it in the browser

Open `index.html` directly, or use the [live demo](https://purpledgetrading.github.io/trading-session-overlap-clock/).

URL options: `?lang=he` for Hebrew, `?tz=Asia/Jerusalem` (or `America/New_York`, `UTC`, `Europe/London`, `America/Chicago`, `Asia/Tokyo`, `Australia/Sydney`) to preselect a display zone.

## Use it from Python

Requires Python 3.9+. On Windows, `zoneinfo` needs the IANA database from the first-party `tzdata` package if the OS does not provide one: `pip install tzdata`.

```bash
python session_clock.py                                   # now, in your local time zone
python session_clock.py --tz Asia/Jerusalem               # display in Israel time
python session_clock.py --tz America/New_York --at 2026-03-16T08:30 --json
python session_clock.py --tz UTC --session london_ny_overlap --session cme_rth
```

`--at` takes ISO 8601. Without an offset it is read in the `--tz` zone; `Z` means UTC.

```python
from datetime import datetime, timezone
import session_clock as sc

now = datetime.now(timezone.utc)
print(sc.active_sessions(now))                 # e.g. ['london', 'new_york', 'cme_eth', 'london_ny_overlap']
st = sc.session_status("london_ny_overlap", now)
print(st.active, st.opens_at, st.closes_at, sc.format_countdown(st.seconds_to_change))
print(sc.build_report(now, "Asia/Jerusalem"))  # dict, same shape as --json
```

Session keys: `sydney`, `tokyo`, `london`, `new_york`, `cme_rth`, `cme_eth`, `london_ny_overlap`, `tokyo_london_overlap`.

## Run the tests

```bash
python -m unittest discover -v
```

## How it works

Each session is a list of `[open, close)` intervals built in its exchange's local time and converted to UTC. Overlaps are the intersection of two interval lists. The current state, next open and next close all come from those intervals, so a DST change in any zone just shifts the UTC boundaries for that day. The browser version uses the same model with the `Intl` time-zone database built into your browser.

## About

Made by [PurplEdge](https://purpledge.io) (PURPLEDGE TECHNOLOGIES LTD, ח.פ. 517382255) as a free, open-source educational tool. Issues and pull requests are welcome on [GitHub](https://github.com/PurplEdgeTrading).

**Educational & analytical market-hours tool only — not investment advice, investment marketing, or portfolio management.**

**כלי שעות שוק לימודי ואנליטי בלבד — אינו מהווה ייעוץ השקעות, שיווק השקעות או ניהול תיקי השקעות.**
