#!/usr/bin/env python3
"""Trading Session & Overlap Clock.

Educational & analytical market-hours tool by PURPLEDGE TECHNOLOGIES LTD (PurplEdge).
https://purpledge.io  ·  MIT License

Computes which major market sessions are open at a given instant, the
London–New York and Tokyo–London overlaps, CME equity index futures regular
(RTH) and extended (ETH) hours, and countdowns to the next open / close.

Pure Python 3 standard library (``zoneinfo`` + ``datetime``). Every session is
defined in its own local exchange time zone, so daylight-saving shifts in
Sydney, London, New York, Chicago and the display zone are handled by the
IANA time-zone database. On Windows, Python's ``zoneinfo`` reads that database
from the first-party ``tzdata`` package (``pip install tzdata``) when the OS
does not provide one.

Hours are typical approximations. Exchange holidays, early closes and
venue-specific schedules are NOT modeled.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from typing import Callable, Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

__version__ = "1.0.0"

TOOL_NAME = "Trading Session & Overlap Clock"
PUBLISHER = "PURPLEDGE TECHNOLOGIES LTD (PurplEdge)"
WEBSITE = "https://purpledge.io"

DISCLAIMER_EN = (
    "Educational & analytical market-hours tool only — not investment advice, "
    "investment marketing, or portfolio management."
)
DISCLAIMER_HE = (
    "כלי שעות שוק לימודי ואנליטי בלבד — אינו מהווה ייעוץ השקעות, "
    "שיווק השקעות או ניהול תיקי השקעות."
)
HOURS_NOTE = (
    "Hours are typical approximations. Exchange holidays, early closes and "
    "venue-specific schedules are not modeled — always confirm with the venue."
)

UTC = timezone.utc
Interval = Tuple[datetime, datetime]  # [start, end) in UTC

# ---------------------------------------------------------------------------
# Session definitions
# ---------------------------------------------------------------------------


def _local_intervals_weekday(open_t: time, close_t: time) -> Callable[[date, ZoneInfo], List[Interval]]:
    """Monday–Friday session from ``open_t`` to ``close_t`` local time."""

    def build(d: date, tz: ZoneInfo) -> List[Interval]:
        if d.weekday() > 4:  # Saturday / Sunday
            return []
        start = datetime.combine(d, open_t, tzinfo=tz)
        end = datetime.combine(d, close_t, tzinfo=tz)
        return [(start.astimezone(UTC), end.astimezone(UTC))]

    return build


# CME Globex equity index futures (America/Chicago):
#   week opens Sunday 17:00 CT, closes Friday 16:00 CT,
#   daily maintenance break 16:00–17:00 CT Monday–Thursday.
#   RTH (regular trading hours) 08:30–15:00 CT Monday–Friday (= 09:30–16:00 ET).
#   ETH (extended trading hours) = Globex hours outside RTH.
CME_OPEN = time(17, 0)
CME_CLOSE = time(16, 0)
CME_RTH_OPEN = time(8, 30)
CME_RTH_CLOSE = time(15, 0)


def _cme_eth(d: date, tz: ZoneInfo) -> List[Interval]:
    # A Globex trading day starts at 17:00 CT on Sunday–Thursday (weekday 6, 0–3)
    # and runs to 16:00 CT the next calendar day.
    if d.weekday() not in (6, 0, 1, 2, 3):
        return []
    nxt = d + timedelta(days=1)
    pieces = [
        (datetime.combine(d, CME_OPEN, tzinfo=tz), datetime.combine(nxt, CME_RTH_OPEN, tzinfo=tz)),
        (datetime.combine(nxt, CME_RTH_CLOSE, tzinfo=tz), datetime.combine(nxt, CME_CLOSE, tzinfo=tz)),
    ]
    return [(s.astimezone(UTC), e.astimezone(UTC)) for s, e in pieces]


@dataclass(frozen=True)
class Session:
    key: str
    name: str
    name_he: str
    tz_name: str
    hours: str  # human description in local exchange time
    builder: Callable[[date, ZoneInfo], List[Interval]]

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.tz_name)


@dataclass(frozen=True)
class Overlap:
    key: str
    name: str
    name_he: str
    parts: Tuple[str, str]
    hours: str


SESSIONS: Dict[str, Session] = {
    s.key: s
    for s in (
        Session("sydney", "Sydney", "סידני", "Australia/Sydney",
                "Mon–Fri 07:00–16:00 Australia/Sydney", _local_intervals_weekday(time(7), time(16))),
        Session("tokyo", "Tokyo", "טוקיו", "Asia/Tokyo",
                "Mon–Fri 09:00–18:00 Asia/Tokyo", _local_intervals_weekday(time(9), time(18))),
        Session("london", "London", "לונדון", "Europe/London",
                "Mon–Fri 08:00–17:00 Europe/London", _local_intervals_weekday(time(8), time(17))),
        Session("new_york", "New York", "ניו יורק", "America/New_York",
                "Mon–Fri 08:00–17:00 America/New_York", _local_intervals_weekday(time(8), time(17))),
        Session("cme_rth", "CME Futures RTH", "חוזים עתידיים CME — שעות רגילות (RTH)", "America/Chicago",
                "Mon–Fri 08:30–15:00 America/Chicago (09:30–16:00 ET)",
                _local_intervals_weekday(CME_RTH_OPEN, CME_RTH_CLOSE)),
        Session("cme_eth", "CME Futures ETH", "חוזים עתידיים CME — שעות מורחבות (ETH)", "America/Chicago",
                "Sun 17:00 – Fri 16:00 America/Chicago outside RTH; daily break 16:00–17:00 CT",
                _cme_eth),
    )
}

OVERLAPS: Dict[str, Overlap] = {
    o.key: o
    for o in (
        Overlap("london_ny_overlap", "London–New York Overlap", "חפיפת לונדון–ניו יורק",
                ("london", "new_york"), "When London and New York are both open"),
        Overlap("tokyo_london_overlap", "Tokyo–London Overlap", "חפיפת טוקיו–לונדון",
                ("tokyo", "london"), "When Tokyo and London are both open"),
    )
}

ORDER: Tuple[str, ...] = tuple(SESSIONS) + tuple(OVERLAPS)


# ---------------------------------------------------------------------------
# Interval engine
# ---------------------------------------------------------------------------


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        raise ValueError("datetime must be timezone-aware")
    return dt.astimezone(UTC)


def _merge(ivs: List[Interval]) -> List[Interval]:
    out: List[Interval] = []
    for s, e in sorted(ivs):
        if out and s <= out[-1][1]:
            if e > out[-1][1]:
                out[-1] = (out[-1][0], e)
        else:
            out.append((s, e))
    return out


def _intersect(a: Sequence[Interval], b: Sequence[Interval]) -> List[Interval]:
    out: List[Interval] = []
    i = j = 0
    while i < len(a) and j < len(b):
        s = max(a[i][0], b[j][0])
        e = min(a[i][1], b[j][1])
        if s < e:
            out.append((s, e))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return out


def intervals_between(key: str, start: datetime, end: datetime) -> List[Interval]:
    """All [open, close) UTC intervals of ``key`` that touch [start, end)."""
    start, end = _ensure_utc(start), _ensure_utc(end)
    if key in OVERLAPS:
        a, b = OVERLAPS[key].parts
        return _intersect(intervals_between(a, start, end), intervals_between(b, start, end))
    if key not in SESSIONS:
        raise KeyError(f"unknown session: {key}")
    sess = SESSIONS[key]
    tz = sess.tz
    d = start.astimezone(tz).date() - timedelta(days=2)
    last = end.astimezone(tz).date() + timedelta(days=1)
    ivs: List[Interval] = []
    while d <= last:
        for s, e in sess.builder(d, tz):
            if e > start and s < end:
                ivs.append((s, e))
        d += timedelta(days=1)
    return _merge(ivs)


@dataclass(frozen=True)
class SessionStatus:
    key: str
    name: str
    name_he: str
    kind: str  # "session" | "overlap"
    hours: str
    active: bool
    opens_at: datetime  # next open (UTC)
    closes_at: datetime  # close of current, or of next, interval (UTC)
    seconds_to_open: int
    seconds_to_close: int

    @property
    def next_change(self) -> datetime:
        return self.closes_at if self.active else self.opens_at

    @property
    def seconds_to_change(self) -> int:
        return self.seconds_to_close if self.active else self.seconds_to_open


def _meta(key: str) -> Tuple[str, str, str, str]:
    if key in SESSIONS:
        s = SESSIONS[key]
        return s.name, s.name_he, "session", s.hours
    if key in OVERLAPS:
        o = OVERLAPS[key]
        return o.name, o.name_he, "overlap", o.hours
    raise KeyError(f"unknown session: {key}")


def session_status(key: str, now: datetime) -> SessionStatus:
    now = _ensure_utc(now)
    name, name_he, kind, hours = _meta(key)
    ivs = intervals_between(key, now - timedelta(days=3), now + timedelta(days=12))
    current = next(((s, e) for s, e in ivs if s <= now < e), None)
    future = [(s, e) for s, e in ivs if s > now]
    if not future:  # pragma: no cover - every session opens at least weekly
        raise RuntimeError(f"no upcoming interval found for {key}")
    nxt = future[0]
    closes = current[1] if current else nxt[1]
    return SessionStatus(
        key=key, name=name, name_he=name_he, kind=kind, hours=hours,
        active=current is not None, opens_at=nxt[0], closes_at=closes,
        seconds_to_open=int((nxt[0] - now).total_seconds()),
        seconds_to_close=int((closes - now).total_seconds()),
    )


def is_active(key: str, now: datetime) -> bool:
    return session_status(key, now).active


def all_statuses(now: datetime, keys: Sequence[str] = ORDER) -> List[SessionStatus]:
    return [session_status(k, now) for k in keys]


def active_sessions(now: datetime) -> List[str]:
    return [s.key for s in all_statuses(now) if s.active]


# ---------------------------------------------------------------------------
# Time-zone helpers
# ---------------------------------------------------------------------------


def resolve_tz(name: Optional[str]) -> Tuple[tzinfo, str]:
    """Return (tzinfo, label). ``None``/``"local"`` = the machine's local zone."""
    if name is None or name.lower() == "local":
        local = datetime.now().astimezone().tzinfo
        return local, "local"
    if name.upper() == "UTC":
        return UTC, "UTC"
    try:
        return ZoneInfo(name), name
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"unknown time zone: {name}") from exc


def to_zone(dt: datetime, tz_name: str) -> datetime:
    tz, _ = resolve_tz(tz_name)
    return _ensure_utc(dt).astimezone(tz)


def parse_at(value: str, tz: tzinfo) -> datetime:
    """Parse ISO 8601. A value without an offset is read in ``tz``; ``Z`` = UTC."""
    raw = value.strip()
    if raw.endswith(("Z", "z")):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(UTC)


def format_countdown(seconds: int) -> str:
    seconds = max(0, int(seconds))
    d, rem = divmod(seconds, 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    if d:
        return f"{d}d {h:02d}h {m:02d}m"
    return f"{h:02d}h {m:02d}m {s:02d}s"


# ---------------------------------------------------------------------------
# Report + CLI
# ---------------------------------------------------------------------------


def build_report(now: datetime, tz_name: Optional[str] = None, keys: Sequence[str] = ORDER) -> dict:
    now = _ensure_utc(now)
    tz, label = resolve_tz(tz_name)

    def iso(dt: datetime, zone: tzinfo) -> str:
        return dt.astimezone(zone).isoformat(timespec="seconds")

    rows = []
    for st in all_statuses(now, keys):
        rows.append({
            "key": st.key,
            "name": st.name,
            "name_he": st.name_he,
            "kind": st.kind,
            "hours": st.hours,
            "active": st.active,
            "opens_at_utc": iso(st.opens_at, UTC),
            "opens_at_local": iso(st.opens_at, tz),
            "closes_at_utc": iso(st.closes_at, UTC),
            "closes_at_local": iso(st.closes_at, tz),
            "seconds_to_open": st.seconds_to_open,
            "seconds_to_close": st.seconds_to_close,
            "next_event": "close" if st.active else "open",
            "countdown": format_countdown(st.seconds_to_change),
        })
    return {
        "tool": TOOL_NAME,
        "version": __version__,
        "publisher": PUBLISHER,
        "website": WEBSITE,
        "now_utc": iso(now, UTC),
        "display_timezone": label,
        "now_local": iso(now, tz),
        "active": [r["key"] for r in rows if r["active"]],
        "sessions": rows,
        "note": HOURS_NOTE,
        "disclaimer_en": DISCLAIMER_EN,
        "disclaimer_he": DISCLAIMER_HE,
    }


def render_text(report: dict) -> str:
    lines = [
        f"{TOOL_NAME} v{__version__} — {PUBLISHER}",
        f"Now: {report['now_local']}  ({report['display_timezone']})   UTC: {report['now_utc']}",
        "",
        f"{'Session':<26}{'Status':<8}{'Next':<7}{'In':<16}{'At (' + report['display_timezone'] + ')'}",
        "-" * 84,
    ]
    for r in report["sessions"]:
        at = r["closes_at_local"] if r["active"] else r["opens_at_local"]
        lines.append(
            f"{r['name']:<26}{'OPEN' if r['active'] else 'closed':<8}"
            f"{r['next_event']:<7}{r['countdown']:<16}{at[:16].replace('T', ' ')}"
        )
    lines += [
        "",
        "Active now: " + (", ".join(r["name"] for r in report["sessions"] if r["active"]) or "none"),
        "",
        report["note"],
        report["disclaimer_en"],
        report["disclaimer_he"],
        f"More: {WEBSITE}",
    ]
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(
        prog="session_clock.py",
        description=f"{TOOL_NAME}. {DISCLAIMER_EN}",
    )
    p.add_argument("--tz", default="local",
                   help="display time zone, e.g. Asia/Jerusalem, America/New_York, Europe/London, UTC (default: local)")
    p.add_argument("--at", help="ISO 8601 instant to evaluate (default: now). No offset = read in --tz.")
    p.add_argument("--session", action="append", choices=ORDER, help="limit output to one or more sessions")
    p.add_argument("--json", action="store_true", help="machine-readable JSON output")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = p.parse_args(argv)

    try:
        tz, _ = resolve_tz(args.tz)
        now = parse_at(args.at, tz) if args.at else datetime.now(UTC)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    report = build_report(now, args.tz, tuple(args.session) if args.session else ORDER)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_text(report))
    return 0


if __name__ == "__main__":  # pragma: no cover
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
