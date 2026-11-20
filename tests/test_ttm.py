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
    AMBIGUOUS_WINDOW,
    DUPLICATE_PERIOD,
    NO_CONTIGUOUS_PREDECESSOR,
    NOT_CONTIGUOUS,
    UNBOUNDED_PERIOD,
    Period,
    anchor_ends,
    chain_index,
    check_window,
    contiguous_chains,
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

CALENDAR_2025 = (
    ("2025-01-01", "2025-03-31"), ("2025-04-01", "2025-06-30"),
    ("2025-07-01", "2025-09-30"), ("2025-10-01", "2025-12-31"),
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


class ContiguousChainTests(unittest.TestCase):
    """Milestone 16.2: candidates formed by following adjacency.

    The distinction from WindowEnumerationTests above is the whole reason
    this exists. Positional enumeration can only see runs of four entries
    that happen to sit together once sorted; a chain walk can see a window
    whose members are separated in sort order by a re-tagged duplicate.
    """

    def test_four_consecutive_quarters_form_one_chain(self):
        chains = contiguous_chains(chain_index(quarters(*CALENDAR_2024)), "2024-12-31")
        self.assertTrue(chains.unique)
        self.assertEqual(
            [(p.start, p.end) for p in chains.chains[0]], list(CALENDAR_2024),
        )

    def test_every_returned_chain_is_contiguous_without_further_checking(self):
        # Contiguity is a property of how the chain was built, so
        # check_window over a returned chain can never fail. That is the
        # invariant the caller relies on when it skips validation.
        index = chain_index(quarters(*CALENDAR_2024, *CALENDAR_2025))
        for end in ("2024-12-31", "2025-03-31", "2025-09-30"):
            for chain in contiguous_chains(index, end).chains:
                self.assertTrue(check_window(chain).valid, end)

    def test_a_missing_quarter_leaves_no_chain_and_says_which(self):
        periods = quarters(
            ("2024-01-01", "2024-03-31"), ("2024-04-01", "2024-06-30"),
            # Jul-Sep 2024 is absent.
            ("2024-10-01", "2024-12-31"))
        chains = contiguous_chains(chain_index(periods), "2024-12-31")
        self.assertEqual(chains.chains, ())
        self.assertEqual(chains.condition, NO_CONTIGUOUS_PREDECESSOR)
        self.assertIn("found 1 of 4", chains.detail)
        self.assertIn("2024-09-30", chains.detail)

    def test_an_overlapping_predecessor_is_not_a_predecessor(self):
        # A quarter starting the same day the previous one ends overlaps by
        # a day. KO tags 2010-07-02 -> 2010-10-01 alongside a quarter ending
        # 2010-07-02 for exactly this reason.
        periods = quarters(
            ("2024-01-01", "2024-03-31"), ("2024-04-01", "2024-06-30"),
            ("2024-07-01", "2024-09-30"), ("2024-09-30", "2024-12-31"))
        chains = contiguous_chains(chain_index(periods), "2024-12-31")
        self.assertEqual(chains.chains, ())
        self.assertEqual(chains.condition, NO_CONTIGUOUS_PREDECESSOR)

    def test_a_chain_never_includes_the_same_quarter_twice(self):
        # The double-counting shape: the anchor quarter tagged twice, which
        # positional enumeration summed as four quarters.
        periods = quarters(
            ("2024-04-01", "2024-06-30"), ("2024-07-01", "2024-09-30"),
            ("2024-10-01", "2024-12-31"), ("2024-10-02", "2024-12-31"))
        for chain in contiguous_chains(chain_index(periods), "2024-12-31").chains:
            ends = [p.end for p in chain]
            self.assertEqual(len(ends), len(set(ends)))

    def test_a_retagged_quarter_does_not_hide_the_contiguous_window(self):
        # MELI's quarter ending 2012-09-30, in miniature: the anchor exists
        # twice, once starting a few days early (an overlap) and once
        # abutting exactly. Sorted by (end, start) the overlapping copy sits
        # between the predecessor and the good copy, so a positional run of
        # four cannot reach the real window -- and a chain walk can.
        periods = quarters(
            ("2024-01-01", "2024-03-31"), ("2024-04-01", "2024-06-30"),
            ("2024-07-01", "2024-09-30"),
            ("2024-09-26", "2024-12-31"),   # re-tagged, overlaps by 5 days
            ("2025-01-01", "2024-12-31"))   # placeholder replaced below
        periods[-1] = Period("2024-10-01", "2024-12-31")
        index = chain_index(periods)

        self.assertEqual(len(valid_windows(periods)), 0)  # positional: nothing
        chains = contiguous_chains(index, "2024-12-31")
        self.assertTrue(chains.unique)
        self.assertEqual(chains.chains[0][-1].start, "2024-10-01")

    def test_two_genuinely_different_windows_are_both_returned(self):
        # This module does not choose. Two predecessors abut the anchor,
        # because the quarter before it is tagged over two different spans,
        # and both chains are real.
        periods = quarters(
            ("2023-09-26", "2023-12-25"), ("2023-10-01", "2023-12-31"),
            ("2023-12-26", "2024-03-31"), ("2024-01-01", "2024-03-31"),
            ("2024-04-01", "2024-06-30"), ("2024-07-01", "2024-09-30"))
        chains = contiguous_chains(chain_index(periods), "2024-09-30")
        self.assertEqual(len(chains.chains), 2)
        self.assertFalse(chains.unique)
        self.assertIsNone(chains.condition)

    def test_a_window_of_one_is_the_period_itself(self):
        # The annual track: a fiscal year's own figure is already annual.
        chains = contiguous_chains(chain_index(quarters(*CALENDAR_2024)), "2024-06-30", size=1)
        self.assertTrue(chains.unique)
        self.assertEqual(chains.chains[0][0].end, "2024-06-30")

    def test_an_unknown_anchor_is_reported_not_raised(self):
        chains = contiguous_chains(chain_index(quarters(*CALENDAR_2024)), "1999-12-31")
        self.assertEqual(chains.chains, ())
        self.assertIn("no period ends 1999-12-31", chains.detail)

    def test_an_anchor_without_a_start_is_unbounded_not_assumed_adjacent(self):
        periods = [Period(None, "2024-12-31")] + quarters(*CALENDAR_2024[:3])
        chains = contiguous_chains(chain_index(periods), "2024-12-31")
        self.assertEqual(chains.chains, ())
        self.assertEqual(chains.condition, UNBOUNDED_PERIOD)

    def test_chains_identical_in_bounds_collapse_to_one(self):
        periods = quarters(*CALENDAR_2024, CALENDAR_2024[-1])
        chains = contiguous_chains(chain_index(periods), "2024-12-31")
        self.assertTrue(chains.unique)

    def test_repetition_alone_never_looks_like_ambiguity(self):
        # The same quarter recorded many times over -- identical bounds --
        # is one window, however many copies there are. If repetition
        # multiplied toward the chain ceiling it would be reported as
        # ambiguity, and nothing here is ambiguous.
        periods = [Period("2024-10-01", "2024-12-31")]
        for start, end in CALENDAR_2024[:3]:
            periods += [Period(start, end)] * 8
        chains = contiguous_chains(chain_index(periods), "2024-12-31")
        self.assertTrue(chains.unique)
        self.assertIsNone(chains.condition)

    def test_too_many_overlapping_tags_is_reported_rather_than_explored(self):
        # Pathological bounds must not become an unbounded search. Each
        # level offers four tags with DISTINCT starts, and the level behind
        # it offers four predecessors for each of those starts, so the walk
        # would reach 4 chains at depth 1, 16 at depth 2 and 64 at depth 3.
        fan = 4
        periods = [Period("2024-10-01", "2024-12-31")]
        ends = ["2024-09-30"]
        for level in range(3):
            starts: list[str] = []
            for end in ends:
                base = date.fromisoformat(end) - timedelta(days=89)
                for i in range(fan):
                    start = (base - timedelta(days=i)).isoformat()
                    periods.append(Period(start, end))
                    starts.append(start)
            ends = [
                (date.fromisoformat(s) - timedelta(days=1)).isoformat() for s in starts
            ]

        chains = contiguous_chains(chain_index(periods), "2024-12-31")
        self.assertEqual(chains.chains, ())
        self.assertEqual(chains.condition, AMBIGUOUS_WINDOW)
        self.assertIn("overlap too heavily", chains.detail)


class AnchorEndTests(unittest.TestCase):

    def test_a_period_end_two_facts_claim_is_one_anchor(self):
        periods = quarters(
            ("2024-10-01", "2024-12-31"), ("2024-09-26", "2024-12-31"),
            ("2024-07-01", "2024-09-30"))
        self.assertEqual(anchor_ends(periods), ["2024-09-30", "2024-12-31"])

    def test_anchors_are_oldest_first(self):
        self.assertEqual(
            anchor_ends(quarters(*CALENDAR_2024)),
            ["2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31"],
        )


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
