"""Milestone 15.11A: TTM window validation, on its own.

Run with:
    python3 -m unittest discover -s tests

These tests exercise the validator through periods alone. Nothing here
mentions a P/E, an FCF Yield, EPS or a share count -- if a future change
makes that impossible, the infrastructure/methodology line has been crossed.
"""

from __future__ import annotations

import json
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.ttm import (
    DUPLICATE_PERIOD,
    NOT_CONTIGUOUS,
    UNBOUNDED_PERIOD,
    Period,
    check_window,
    evaluate_windows,
    valid_windows,
)

NORMALIZED = Path(__file__).parent.parent / "data" / "normalized"


def quarters(*bounds) -> list[Period]:
    return [Period(start=s, end=e) for s, e in bounds]


CALENDAR_2024 = (
    ("2024-01-01", "2024-03-31"), ("2024-04-01", "2024-06-30"),
    ("2024-07-01", "2024-09-30"), ("2024-10-01", "2024-12-31"),
)


class ContiguityTests(unittest.TestCase):

    def test_four_consecutive_quarters_are_valid(self):
        r = check_window(tuple(quarters(*CALENDAR_2024)))
        self.assertTrue(r.valid)
        self.assertIsNone(r.condition)
        self.assertEqual(r.anchor_end, "2024-12-31")
        self.assertEqual(r.span_days, 366)  # 2024 is a leap year

    def test_a_gap_is_rejected_and_measured(self):
        r = check_window(tuple(quarters(
            ("2024-01-01", "2024-03-31"), ("2024-04-01", "2024-06-30"),
            ("2024-10-01", "2024-12-31"), ("2025-01-01", "2025-03-31"))))
        self.assertFalse(r.valid)
        self.assertEqual(r.condition, NOT_CONTIGUOUS)
        self.assertIn("92 days", r.detail)

    def test_an_overlap_is_rejected(self):
        r = check_window(tuple(quarters(
            ("2024-01-01", "2024-03-31"), ("2024-03-15", "2024-06-30"),
            ("2024-07-01", "2024-09-30"), ("2024-10-01", "2024-12-31"))))
        self.assertFalse(r.valid)
        self.assertEqual(r.condition, NOT_CONTIGUOUS)
        self.assertIn("overlap", r.detail)

    def test_a_repeated_period_is_rejected(self):
        # The INTC shape: one quarter tagged twice would be summed twice.
        r = check_window(tuple(quarters(
            ("2024-01-01", "2024-03-31"), ("2024-04-01", "2024-06-30"),
            ("2024-04-01", "2024-06-30"), ("2024-07-01", "2024-09-30"))))
        self.assertFalse(r.valid)
        self.assertEqual(r.condition, DUPLICATE_PERIOD)

    def test_a_period_without_a_start_cannot_be_checked(self):
        r = check_window((Period(None, "2024-03-31"), *quarters(*CALENDAR_2024[1:])))
        self.assertFalse(r.valid)
        self.assertEqual(r.condition, UNBOUNDED_PERIOD)
        self.assertIsNone(r.span_days)


class CalendarIndependenceTests(unittest.TestCase):
    """The rule must never assume a period LENGTH."""

    def test_52_53_week_quarters_of_unequal_length_are_valid(self):
        # 13/13/13/14-week year: lengths differ, adjacency does not.
        r = check_window(tuple(quarters(
            ("2024-01-29", "2024-04-28"), ("2024-04-29", "2024-07-28"),
            ("2024-07-29", "2024-10-27"), ("2024-10-28", "2025-02-02"))))
        self.assertTrue(r.valid)
        self.assertGreater(r.span_days, 366)  # a 53-week year is longer

    def test_non_calendar_fiscal_year_is_valid(self):
        r = check_window(tuple(quarters(
            ("2024-06-01", "2024-08-31"), ("2024-09-01", "2024-11-30"),
            ("2024-12-01", "2025-02-28"), ("2025-03-01", "2025-05-31"))))
        self.assertTrue(r.valid)

    def test_a_365_day_span_built_from_a_gap_is_still_rejected(self):
        # Span alone cannot see the hole; adjacency can. This is why the
        # span-threshold alternative was rejected.
        r = check_window(tuple(quarters(
            ("2024-01-01", "2024-03-31"), ("2024-07-01", "2024-09-30"),
            ("2024-10-01", "2024-12-31"), ("2025-01-01", "2025-03-31"))))
        self.assertFalse(r.valid)
        self.assertEqual(r.condition, NOT_CONTIGUOUS)


class WindowEnumerationTests(unittest.TestCase):

    def test_invalid_windows_are_returned_not_dropped(self):
        # The caller needs them to record WHY a period produced no value.
        # One gap (Jul-Sep 2024 missing) poisons every window containing it;
        # the first clean window is the one entirely past it.
        periods = quarters(
            ("2024-01-01", "2024-03-31"), ("2024-04-01", "2024-06-30"),
            ("2024-10-01", "2024-12-31"), ("2025-01-01", "2025-03-31"),
            ("2025-04-01", "2025-06-30"), ("2025-07-01", "2025-09-30"))
        results = evaluate_windows(periods)
        self.assertEqual(len(results), 3)
        self.assertEqual([r.valid for r in results], [False, False, True])
        self.assertEqual(len(valid_windows(periods)), 1)
        self.assertEqual(valid_windows(periods)[0].anchor_end, "2025-09-30")

    def test_fewer_periods_than_the_window_yields_nothing(self):
        self.assertEqual(evaluate_windows(quarters(*CALENDAR_2024[:3])), [])

    def test_payload_is_carried_through_untouched(self):
        marker = object()
        periods = [Period(s, e, marker) for s, e in CALENDAR_2024]
        w = valid_windows(periods)[0]
        self.assertTrue(all(p.payload is marker for p in w.periods))


class RealDataTests(unittest.TestCase):
    """Against the actual filings -- reproducing the measurements that
    justified the rule, without naming any metric."""

    @classmethod
    def setUpClass(cls):
        if not NORMALIZED.exists() or not any(NORMALIZED.glob("*_normalized.json")):
            raise unittest.SkipTest("no normalized data")
        cls.data = {p.stem.split("_")[0]: json.loads(p.read_text())
                    for p in sorted(NORMALIZED.glob("*_normalized.json"))}

    def _periods(self, ticker, metric):
        return [Period(f["start"], f["end"])
                for f in self.data[ticker].get(metric, []) if f["period_type"] == "Q"]

    def test_the_rule_rejects_real_non_consecutive_windows(self):
        # diluted_eps has no Q4 anywhere, so its windows cannot cross a
        # fiscal year end. Named here only as a source of real periods.
        results = evaluate_windows(self._periods("META", "diluted_eps"))
        self.assertTrue(results)
        self.assertTrue(any(not r.valid for r in results))

    def test_every_accepted_window_really_is_consecutive(self):
        checked = 0
        for ticker in self.data:
            for metric in ("diluted_eps", "cash_flow_from_operations"):
                for w in valid_windows(self._periods(ticker, metric)):
                    for a, b in zip(w.periods, w.periods[1:]):
                        self.assertEqual(
                            date.fromisoformat(b.start),
                            date.fromisoformat(a.end) + timedelta(days=1),
                            f"{ticker} {metric} {w.anchor_end}")
                    checked += 1
        self.assertGreater(checked, 100)

    def test_no_accepted_window_spans_far_more_than_a_year(self):
        # A consequence, never the test: adjacency is what is enforced.
        for ticker in self.data:
            for metric in ("diluted_eps", "cash_flow_from_operations"):
                for w in valid_windows(self._periods(ticker, metric)):
                    self.assertLess(w.span_days, 400, f"{ticker} {metric} {w.anchor_end}")
