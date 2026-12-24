"""Unit tests for session_clock.py — run with: python -m unittest discover -v"""

import codecs
import io
import json
import os
import re
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone

import session_clock as sc

UTC = timezone.utc
HERE = os.path.dirname(os.path.abspath(__file__))


def u(y, mo, d, h=0, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=UTC)


def run_cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = sc.main(list(args))
    return code, out.getvalue(), err.getvalue()


class TestMajorSessions(unittest.TestCase):
    # Wed 14 Jan 2026 (northern winter: London GMT, New York EST, Sydney AEDT)

    def test_sydney_open_winter_utc(self):
        # 07:00 AEDT (UTC+11) Thursday = 20:00 UTC Wednesday
        self.assertFalse(sc.is_active("sydney", u(2026, 1, 14, 19, 59)))
        self.assertTrue(sc.is_active("sydney", u(2026, 1, 14, 20, 0)))
        st = sc.session_status("sydney", u(2026, 1, 14, 20, 0))
        self.assertEqual(st.closes_at, u(2026, 1, 15, 5, 0))

    def test_sydney_open_july_aest(self):
        # July: AEST (UTC+10) → 07:00 local = 21:00 UTC previous day
        self.assertFalse(sc.is_active("sydney", u(2026, 7, 14, 20, 30)))
        self.assertTrue(sc.is_active("sydney", u(2026, 7, 14, 21, 0)))

    def test_tokyo_hours(self):
        # Tokyo has no DST: 09:00–18:00 JST = 00:00–09:00 UTC
        self.assertTrue(sc.is_active("tokyo", u(2026, 1, 14, 0, 0)))
        self.assertTrue(sc.is_active("tokyo", u(2026, 1, 14, 8, 59)))
        self.assertFalse(sc.is_active("tokyo", u(2026, 1, 14, 9, 0)))
        self.assertTrue(sc.is_active("tokyo", u(2026, 7, 15, 0, 0)))

    def test_london_winter_and_summer(self):
        self.assertTrue(sc.is_active("london", u(2026, 1, 14, 8, 0)))
        self.assertFalse(sc.is_active("london", u(2026, 1, 14, 7, 59)))
        self.assertTrue(sc.is_active("london", u(2026, 7, 15, 7, 0)))   # BST
        self.assertFalse(sc.is_active("london", u(2026, 7, 15, 16, 0)))  # 17:00 BST close

    def test_new_york_winter_and_summer(self):
        self.assertTrue(sc.is_active("new_york", u(2026, 1, 14, 13, 0)))   # 08:00 EST
        self.assertFalse(sc.is_active("new_york", u(2026, 1, 14, 12, 59)))
        self.assertTrue(sc.is_active("new_york", u(2026, 7, 15, 12, 0)))   # 08:00 EDT
        self.assertFalse(sc.is_active("new_york", u(2026, 7, 15, 21, 0)))  # 17:00 EDT close

    def test_active_sessions_snapshot(self):
        self.assertEqual(
            sc.active_sessions(u(2026, 1, 14, 14, 0)),
            ["london", "new_york", "cme_eth", "london_ny_overlap"],
        )


class TestCmeFutures(unittest.TestCase):

    def test_rth_window(self):
        # 08:30–15:00 CT = 14:30–21:00 UTC in January (CST, UTC-6)
        self.assertFalse(sc.is_active("cme_rth", u(2026, 1, 14, 14, 29)))
        self.assertTrue(sc.is_active("cme_rth", u(2026, 1, 14, 14, 30)))
        self.assertFalse(sc.is_active("cme_rth", u(2026, 1, 14, 21, 0)))

    def test_rth_and_eth_mutually_exclusive(self):
        t = u(2026, 1, 12)
        while t < u(2026, 1, 19):
            self.assertFalse(sc.is_active("cme_rth", t) and sc.is_active("cme_eth", t), t)
            t += timedelta(minutes=30)

    def test_eth_before_rth_and_after(self):
        self.assertTrue(sc.is_active("cme_eth", u(2026, 1, 14, 14, 0)))   # 08:00 CT
        self.assertTrue(sc.is_active("cme_eth", u(2026, 1, 14, 21, 30)))  # 15:30 CT

    def test_daily_maintenance_break(self):
        # 16:00–17:00 CT = 22:00–23:00 UTC in January
        st = sc.session_status("cme_eth", u(2026, 1, 14, 22, 30))
        self.assertFalse(st.active)
        self.assertEqual(st.opens_at, u(2026, 1, 14, 23, 0))
        self.assertEqual(st.seconds_to_open, 1800)

    def test_weekly_close_friday_and_sunday_reopen(self):
        st = sc.session_status("cme_eth", u(2026, 1, 16, 22, 30))  # Fri 16:30 CT
        self.assertFalse(st.active)
        self.assertEqual(st.opens_at, u(2026, 1, 18, 23, 0))  # Sun 17:00 CT
        self.assertTrue(sc.is_active("cme_eth", u(2026, 1, 18, 23, 30)))

    def test_cme_summer_cdt(self):
        # July: CDT (UTC-5) → RTH 13:30–20:00 UTC
        self.assertTrue(sc.is_active("cme_rth", u(2026, 7, 15, 13, 30)))
        self.assertFalse(sc.is_active("cme_rth", u(2026, 7, 15, 20, 0)))


class TestOverlaps(unittest.TestCase):

    def test_london_ny_winter(self):
        st = sc.session_status("london_ny_overlap", u(2026, 1, 14, 10, 0))
        self.assertFalse(st.active)
        self.assertEqual(st.opens_at, u(2026, 1, 14, 13, 0))
        self.assertEqual(st.closes_at, u(2026, 1, 14, 17, 0))

    def test_london_ny_summer(self):
        st = sc.session_status("london_ny_overlap", u(2026, 7, 15, 13, 0))
        self.assertTrue(st.active)
        self.assertEqual(st.closes_at, u(2026, 7, 15, 16, 0))
        ivs = sc.intervals_between("london_ny_overlap", u(2026, 7, 15), u(2026, 7, 16))
        self.assertEqual(ivs, [(u(2026, 7, 15, 12, 0), u(2026, 7, 15, 16, 0))])

    def test_tokyo_london_winter_and_summer(self):
        self.assertEqual(
            sc.intervals_between("tokyo_london_overlap", u(2026, 1, 14), u(2026, 1, 15)),
            [(u(2026, 1, 14, 8, 0), u(2026, 1, 14, 9, 0))],
        )
        self.assertEqual(
            sc.intervals_between("tokyo_london_overlap", u(2026, 7, 15), u(2026, 7, 16)),
            [(u(2026, 7, 15, 7, 0), u(2026, 7, 15, 9, 0))],
        )

    def test_overlap_implies_both_parts(self):
        t = u(2026, 3, 9)
        while t < u(2026, 3, 16):
            for key, (a, b) in (("london_ny_overlap", ("london", "new_york")),
                                ("tokyo_london_overlap", ("tokyo", "london"))):
                self.assertEqual(sc.is_active(key, t), sc.is_active(a, t) and sc.is_active(b, t), (key, t))
            t += timedelta(minutes=60)


class TestWeekends(unittest.TestCase):

    def test_saturday_everything_closed(self):
        self.assertEqual(sc.active_sessions(u(2026, 1, 17, 12, 0)), [])

    def test_sunday_evening_sydney_and_cme_reopen(self):
        # Sun 18 Jan 23:30 UTC = Mon 10:30 Sydney, Sun 17:30 Chicago
        self.assertEqual(sc.active_sessions(u(2026, 1, 18, 23, 30)), ["sydney", "cme_eth"])

    def test_weekend_countdown_to_sydney(self):
        st = sc.session_status("sydney", u(2026, 1, 17, 12, 0))
        self.assertFalse(st.active)
        self.assertEqual(st.opens_at, u(2026, 1, 18, 20, 0))  # Mon 07:00 AEDT
        self.assertEqual(st.seconds_to_open, 32 * 3600)

    def test_friday_ny_close_next_open_monday(self):
        st = sc.session_status("new_york", u(2026, 1, 16, 22, 0))
        self.assertFalse(st.active)
        self.assertEqual(st.opens_at, u(2026, 1, 19, 13, 0))


class TestDstTransitions(unittest.TestCase):

    def test_us_dst_before_uk_dst_march_gap(self):
        # 16 Mar 2026: US already on EDT, UK still on GMT → 5-hour overlap 12:00–17:00 UTC
        self.assertEqual(
            sc.intervals_between("london_ny_overlap", u(2026, 3, 16), u(2026, 3, 17)),
            [(u(2026, 3, 16, 12, 0), u(2026, 3, 16, 17, 0))],
        )

    def test_uk_falls_back_before_us_october_gap(self):
        # 26 Oct 2026: UK back on GMT (25 Oct), US still on EDT until 1 Nov
        self.assertEqual(
            sc.intervals_between("london_ny_overlap", u(2026, 10, 26), u(2026, 10, 27)),
            [(u(2026, 10, 26, 12, 0), u(2026, 10, 26, 17, 0))],
        )

    def test_new_york_open_shifts_across_spring_forward(self):
        # Fri 6 Mar (EST) open 13:00 UTC → Mon 9 Mar (EDT) open 12:00 UTC
        st = sc.session_status("new_york", u(2026, 3, 6, 22, 0))
        self.assertEqual(st.opens_at, u(2026, 3, 9, 12, 0))

    def test_sydney_dst_end_april(self):
        # Sydney leaves AEDT on Sun 5 Apr 2026 → Mon 6 Apr opens 21:00 UTC (Sun)
        st = sc.session_status("sydney", u(2026, 4, 4, 12, 0))
        self.assertEqual(st.opens_at, u(2026, 4, 5, 21, 0))

    def test_cme_sunday_open_after_fall_back(self):
        # Sun 1 Nov 2026: US falls back to CST → Globex opens 17:00 CST = 23:00 UTC
        st = sc.session_status("cme_eth", u(2026, 10, 31, 12, 0))
        self.assertEqual(st.opens_at, u(2026, 11, 1, 23, 0))


class TestTimezones(unittest.TestCase):

    def test_jerusalem_winter_offset(self):
        self.assertEqual(sc.to_zone(u(2026, 1, 14, 13, 0), "Asia/Jerusalem").strftime("%H:%M %z"), "15:00 +0200")

    def test_jerusalem_summer_offset(self):
        self.assertEqual(sc.to_zone(u(2026, 7, 15, 12, 0), "Asia/Jerusalem").strftime("%H:%M %z"), "15:00 +0300")

    def test_new_york_and_london_conversion(self):
        t = u(2026, 7, 15, 12, 0)
        self.assertEqual(sc.to_zone(t, "America/New_York").strftime("%H:%M %Z"), "08:00 EDT")
        self.assertEqual(sc.to_zone(t, "Europe/London").strftime("%H:%M %Z"), "13:00 BST")

    def test_utc_identity(self):
        t = u(2026, 1, 14, 9, 30)
        self.assertEqual(sc.to_zone(t, "UTC"), t)
        self.assertEqual(sc.resolve_tz("utc")[1], "UTC")

    def test_parse_at_naive_uses_display_zone(self):
        tz, _ = sc.resolve_tz("Asia/Jerusalem")
        self.assertEqual(sc.parse_at("2026-01-14T15:00", tz), u(2026, 1, 14, 13, 0))
        self.assertEqual(sc.parse_at("2026-01-14T13:00Z", tz), u(2026, 1, 14, 13, 0))

    def test_unknown_timezone_rejected(self):
        with self.assertRaises(ValueError):
            sc.resolve_tz("Mars/Olympus_Mons")

    def test_naive_datetime_rejected(self):
        with self.assertRaises(ValueError):
            sc.session_status("london", datetime(2026, 1, 14, 9, 0))

    def test_report_local_times_in_jerusalem(self):
        rep = sc.build_report(u(2026, 1, 14, 10, 0), "Asia/Jerusalem", ("london_ny_overlap",))
        row = rep["sessions"][0]
        self.assertEqual(row["opens_at_local"], "2026-01-14T15:00:00+02:00")
        self.assertEqual(row["opens_at_utc"], "2026-01-14T13:00:00+00:00")


class TestFormattingAndCli(unittest.TestCase):

    def test_format_countdown(self):
        self.assertEqual(sc.format_countdown(3725), "01h 02m 05s")
        self.assertEqual(sc.format_countdown(90061), "1d 01h 01m")
        self.assertEqual(sc.format_countdown(-5), "00h 00m 00s")

    def test_cli_json(self):
        code, out, _ = run_cli("--at", "2026-01-14T14:00Z", "--tz", "America/New_York", "--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["display_timezone"], "America/New_York")
        self.assertEqual(data["now_local"], "2026-01-14T09:00:00-05:00")
        self.assertEqual([r["key"] for r in data["sessions"]], list(sc.ORDER))
        self.assertIn("london_ny_overlap", data["active"])
        self.assertEqual(len(data["sessions"]), 8)

    def test_cli_text_contains_rows_and_disclaimers(self):
        code, out, _ = run_cli("--at", "2026-01-17T12:00Z", "--tz", "UTC")
        self.assertEqual(code, 0)
        for name in ("Sydney", "Tokyo", "London", "New York", "CME Futures RTH", "CME Futures ETH",
                     "London–New York Overlap", "Tokyo–London Overlap"):
            self.assertIn(name, out)
        self.assertIn("Active now: none", out)
        self.assertIn(sc.DISCLAIMER_EN, out)
        self.assertIn(sc.DISCLAIMER_HE, out)

    def test_cli_session_filter(self):
        code, out, _ = run_cli("--at", "2026-01-14T14:00Z", "--tz", "UTC", "--session", "tokyo", "--json")
        self.assertEqual(code, 0)
        self.assertEqual([r["key"] for r in json.loads(out)["sessions"]], ["tokyo"])

    def test_cli_bad_timezone_exit_code(self):
        code, out, err = run_cli("--tz", "Nowhere/Land")
        self.assertEqual(code, 2)
        self.assertIn("unknown time zone", err)


class TestCompliance(unittest.TestCase):
    EN = "Educational & analytical market-hours tool only — not investment advice, investment marketing, or portfolio management."
    HE = "כלי שעות שוק לימודי ואנליטי בלבד — אינו מהווה ייעוץ השקעות, שיווק השקעות או ניהול תיקי השקעות."

    def test_exact_disclaimer_constants(self):
        self.assertEqual(sc.DISCLAIMER_EN, self.EN)
        self.assertEqual(sc.DISCLAIMER_HE, self.HE)

    def test_json_carries_exact_disclaimers(self):
        rep = sc.build_report(u(2026, 1, 14, 12, 0), "UTC")
        self.assertEqual(rep["disclaimer_en"], self.EN)
        self.assertEqual(rep["disclaimer_he"], self.HE)

    def test_disclaimers_present_in_html_and_readme(self):
        for fn in ("index.html", "README.md"):
            with open(os.path.join(HERE, fn), encoding="utf-8") as f:
                text = f.read()
            self.assertIn(self.EN, text, fn)
            self.assertIn(self.HE, text, fn)

    def test_no_restricted_terms_in_any_file(self):
        # stored ROT13-encoded so this file does not contain the terms itself
        encoded = ["CBP", "UIA", "YIA", "Ibyhzr Cebsvyr", "IRPGBE", "Genqr Gvpxrg", "Znexrg Ercynl",
                   "FpberOT", "Cebc-Svez Fnsr", "jva engr", "fvtanyf", "thnenagrrq cebsvg"]
        terms = [codecs.decode(t, "rot13").lower() for t in encoded]
        for fn in ("session_clock.py", "test_session_clock.py", "index.html", "README.md", "LICENSE"):
            with open(os.path.join(HERE, fn), encoding="utf-8") as f:
                text = f.read().lower()
            for term in terms:
                self.assertNotIn(term, text, f"{fn}: restricted term found")

    def test_html_is_self_contained(self):
        with open(os.path.join(HERE, "index.html"), encoding="utf-8") as f:
            html = f.read()
        # no externally loaded resources (canonical / hreflang metadata links are not fetched)
        self.assertIsNone(re.search(r'<(script|img|iframe|audio|video|source)[^>]+src=["\']https?://', html, re.I))
        for tag in re.findall(r"<link\b[^>]*>", html, re.I):
            if re.search(r'rel=["\'](stylesheet|icon|preload|prefetch|preconnect|modulepreload|manifest)', tag, re.I):
                self.assertNotRegex(tag, r'href=["\']https?://')
        self.assertNotRegex(html, r"url\(\s*['\"]?https?://")
        self.assertNotIn("@import", html)
        self.assertNotIn("fonts.googleapis", html)
        self.assertIn('href="https://purpledgetrading.github.io/trading-session-overlap-clock/"', html)
        self.assertIn("517382255", html)

    def test_html_jsonld_valid(self):
        with open(os.path.join(HERE, "index.html"), encoding="utf-8") as f:
            html = f.read()
        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m)
        data = json.loads(m.group(1))
        types = {node["@type"] for node in data["@graph"]}
        self.assertTrue({"SoftwareApplication", "Organization"} <= types)
        org = next(n for n in data["@graph"] if n["@type"] == "Organization")
        self.assertEqual(org["name"], "PURPLEDGE TECHNOLOGIES LTD")
        self.assertEqual(org["url"], "https://purpledge.io")
        self.assertIn("https://github.com/PurplEdgeTrading", org["sameAs"])

    def test_license_mit(self):
        with open(os.path.join(HERE, "LICENSE"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("MIT License", text)
        self.assertIn("Copyright (c) 2026 PURPLEDGE TECHNOLOGIES LTD", text)


if __name__ == "__main__":
    unittest.main()
