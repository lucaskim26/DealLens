"""Milestone 16.2: one P/E per period, or none.

Run with:
    python3 -m unittest discover -s tests

WHAT THIS FILE DEFENDS
----------------------
The published tree held 8 period ends with TWO different P/E values each.
SBUX's quarter ending 2009-06-28 appeared as both 81.71 and 36.60: one
window skipped a quarter outright, the other counted the anchor quarter
twice. Nothing recorded which to believe, and a reader shown one of them had
no way to know the other existed.

The cause was candidate formation. `compute_pe_ratio` took its trailing-
twelve-month window by POSITION over a list sorted by period end --
`q_facts[i-3:i+1]` -- which assumes one fact per period end and no gaps.
Both assumptions are false in SEC filings: a filer re-tags the same quarter
in a later filing with a start date a few days different, and quarters go
missing from a company's XBRL history.

So the tests below come in two layers:

  - the RULE, on fixtures: a window is four CONSECUTIVE quarters, a period
    end yields at most one value, and candidates that disagree produce
    nothing rather than a number;
  - the CASES, on the real filings: the exact four period ends the audit
    found, each of which must now resolve or abstain, never publish twice.

The fixtures are what survives a fresh checkout with no data/ directory.
The real-data cases are what proves these particular companies are fixed.
"""

from __future__ import annotations

import json
import sys
import unittest
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.basis import detect_basis_events
from src.companies import TICKER_TO_CIK
from src.market_data import MarketPrice, load_parsed_prices
from src.models import CalculatedMetric, NormalizedFact
from src.normalize import normalize_all
from src.ttm import AMBIGUOUS_WINDOW, NO_CONTIGUOUS_PREDECESSOR
from src.valuation import compute_pe_ratio, withdraw_contested_periods

ROOT = Path(__file__).parent.parent
RAW_DIR = ROOT / "data" / "raw"
MARKET_DIR = ROOT / "data" / "market"


def eps(start: str, end: str, value: float, filed: str, **overrides) -> NormalizedFact:
    """A quarterly diluted-EPS fact with real period bounds.

    `start` is mandatory and positional on purpose. A default start is what
    let the previous fixtures describe four quarters that all began on the
    same day -- a shape no filer reports, and the reason a window taken by
    position looked correct in tests while being wrong in production."""
    fields = dict(
        metric="diluted_eps", label="diluted_eps", statement="income_statement",
        concept="EarningsPerShareDiluted", unit="USD/shares", period_type="Q",
        fiscal_year=int(end[:4]), fiscal_period="Q1", start=start, end=end,
        value=value, form="10-Q", filed=filed,
        accession_number="0000000000-00-000000",
        filing_fiscal_year=None, filing_fiscal_period=None,
        revision_type="none", original_value=None, original_form=None,
        original_filed=None, original_accession_number=None,
    )
    fields.update(overrides)
    return NormalizedFact(**fields)


def price(date: str, close: float = 100.0) -> MarketPrice:
    return MarketPrice(date=date, close=close)


FOUR_QUARTERS_2024 = [
    eps("2024-01-01", "2024-03-31", 0.50, "2024-05-01"),
    eps("2024-04-01", "2024-06-30", 0.60, "2024-08-01"),
    eps("2024-07-01", "2024-09-30", 0.40, "2024-11-01"),
    eps("2024-10-01", "2024-12-31", 0.50, "2025-02-15"),
]


class OneValuePerPeriodTests(unittest.TestCase):
    """The invariant, stated directly: at most one output per
    (metric, period_type, end)."""

    def _pe(self, facts, prices=None, events=None):
        return compute_pe_ratio(
            {"diluted_eps": facts}, prices or [price("2025-02-17", 100.0)], events or [],
        )

    def test_a_contiguous_window_produces_exactly_one_value(self):
        results, _ = self._pe(FOUR_QUARTERS_2024)
        anchored = [r for r in results if r.end == "2024-12-31"]
        self.assertEqual(len(anchored), 1)
        self.assertAlmostEqual(anchored[0].value, 100.0 / 2.0)

    def test_a_retagged_anchor_quarter_still_produces_exactly_one_value(self):
        # The shape behind all 8 published duplicates: the anchor quarter
        # recorded twice, with starts three days apart and the same value.
        # Positional formation built two windows from this, one of which
        # counted the anchor twice.
        facts = FOUR_QUARTERS_2024 + [
            eps("2024-09-28", "2024-12-31", 0.50, "2026-02-15"),
        ]
        results, _ = self._pe(facts)
        anchored = [r for r in results if r.end == "2024-12-31"]
        self.assertEqual(len(anchored), 1)
        # And it is the window whose quarters abut exactly, not the one that
        # overlaps the preceding quarter by three days.
        self.assertAlmostEqual(anchored[0].value, 100.0 / 2.0)

    def test_no_window_ever_counts_the_anchor_quarter_twice(self):
        facts = FOUR_QUARTERS_2024 + [
            eps("2024-09-28", "2024-12-31", 0.50, "2026-02-15"),
        ]
        results, _ = self._pe(facts)
        for result in results:
            ends = [i.end for i in result.inputs if i.metric == "diluted_eps"]
            self.assertEqual(len(ends), len(set(ends)), f"{result.end} repeats a quarter")

    def test_a_period_end_claimed_by_two_facts_is_one_period(self):
        # Both copies of the anchor are described in the output's evidence
        # exactly once between them -- not once per copy.
        facts = FOUR_QUARTERS_2024 + [
            eps("2024-09-28", "2024-12-31", 0.50, "2026-02-15"),
        ]
        results, skipped = self._pe(facts)
        ends = [r.end for r in results]
        self.assertEqual(len(ends), len(set(ends)))
        self.assertEqual(
            sorted(set(ends) | {s.end for s in skipped}),
            ["2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31"],
        )

    def test_the_annual_track_also_yields_one_value_per_period(self):
        # The annual track had the same structural exposure as the quarterly
        # one -- one output per fact, with nothing to stop two facts for one
        # fiscal year becoming two P/E values. No company in the current
        # universe has that shape, which is why it never surfaced.
        annual = [
            eps("2024-01-01", "2024-12-31", 2.0, "2025-02-15", period_type="FY",
                fiscal_period="FY"),
            # The same fiscal year re-filed with a start a day earlier.
            eps("2023-12-31", "2024-12-31", 2.0, "2025-02-15", period_type="FY",
                fiscal_period="FY"),
        ]
        results, _ = self._pe(annual)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].period_type, "FY")
        self.assertAlmostEqual(results[0].value, 50.0)

    def test_an_annual_period_whose_two_filings_disagree_publishes_neither(self):
        annual = [
            eps("2024-01-01", "2024-12-31", 2.0, "2025-02-15", period_type="FY",
                fiscal_period="FY"),
            eps("2023-12-31", "2024-12-31", 4.0, "2025-02-15", period_type="FY",
                fiscal_period="FY"),
        ]
        results, skipped = self._pe(annual)
        self.assertEqual(results, [])
        self.assertEqual(skipped[0].condition, AMBIGUOUS_WINDOW)


class MissingAndOverlappingWindowTests(unittest.TestCase):

    def _pe(self, facts):
        return compute_pe_ratio(
            {"diluted_eps": facts}, [price("2025-02-17", 100.0)], [],
        )

    def test_a_missing_quarter_withholds_the_value_and_records_why(self):
        facts = [
            eps("2024-01-01", "2024-03-31", 0.50, "2024-05-01"),
            # Apr-Jun 2024 never filed.
            eps("2024-07-01", "2024-09-30", 0.40, "2024-11-01"),
            eps("2024-10-01", "2024-12-31", 0.50, "2025-02-15"),
        ]
        results, skipped = self._pe(facts)
        self.assertEqual(results, [])
        anchor = [s for s in skipped if s.end == "2024-12-31"]
        self.assertEqual(anchor[0].condition, NO_CONTIGUOUS_PREDECESSOR)
        self.assertIn("2024-06-30", anchor[0].reason)

    def test_an_overlapping_quarter_is_not_a_contiguous_predecessor(self):
        # Two quarters that share a day are not twelve months; summing them
        # double-counts that day's earnings.
        facts = [
            eps("2024-01-01", "2024-03-31", 0.50, "2024-05-01"),
            eps("2024-04-01", "2024-06-30", 0.60, "2024-08-01"),
            eps("2024-06-30", "2024-09-30", 0.40, "2024-11-01"),
            eps("2024-10-01", "2024-12-31", 0.50, "2025-02-15"),
        ]
        results, skipped = self._pe(facts)
        self.assertEqual(results, [])
        self.assertEqual(
            {s.condition for s in skipped}, {NO_CONTIGUOUS_PREDECESSOR},
        )

    def test_a_window_spanning_years_is_rejected_however_many_quarters_it_has(self):
        # Four quarters, one of them from 2014: the shape M15.11 found
        # labelled "trailing twelve months" over 2,557 days.
        facts = [
            eps("2014-10-01", "2014-12-31", 0.10, "2015-02-15"),
            eps("2024-04-01", "2024-06-30", 0.60, "2024-08-01"),
            eps("2024-07-01", "2024-09-30", 0.40, "2024-11-01"),
            eps("2024-10-01", "2024-12-31", 0.50, "2025-02-15"),
        ]
        results, _ = self._pe(facts)
        self.assertEqual(results, [])

    def test_history_before_four_quarters_exist_is_withheld_with_a_reason(self):
        results, skipped = self._pe(FOUR_QUARTERS_2024)
        self.assertEqual([r.end for r in results], ["2024-12-31"])
        self.assertEqual(
            [(s.end, s.condition) for s in skipped],
            [("2024-03-31", NO_CONTIGUOUS_PREDECESSOR),
             ("2024-06-30", NO_CONTIGUOUS_PREDECESSOR),
             ("2024-09-30", NO_CONTIGUOUS_PREDECESSOR)],
        )

    def test_valid_periods_are_preserved_as_history_lengthens(self):
        # Eight consecutive quarters: five period ends can anchor a
        # twelve-month window, and all five keep their value.
        facts = FOUR_QUARTERS_2024 + [
            eps("2025-01-01", "2025-03-31", 0.55, "2025-05-01"),
            eps("2025-04-01", "2025-06-30", 0.65, "2025-08-01"),
            eps("2025-07-01", "2025-09-30", 0.45, "2025-11-01"),
            eps("2025-10-01", "2025-12-31", 0.55, "2026-02-15"),
        ]
        prices = [price(d, 100.0) for d in
                  ("2025-02-17", "2025-05-05", "2025-08-04", "2025-11-03", "2026-02-16")]
        results, _ = compute_pe_ratio({"diluted_eps": facts}, prices, [])
        self.assertEqual(
            [r.end for r in results],
            ["2024-12-31", "2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"],
        )


class AmbiguityTests(unittest.TestCase):
    """When candidates disagree, nothing is published.

    This is the guard that makes "at most one value" honest rather than
    cosmetic. Measured over the current universe it never fires -- every
    period end resolves to one answer or to none -- so it is tested here
    only, and deliberately: a guard that has never been exercised is a
    guess about what it does."""

    def _two_disagreeing_windows(self):
        # One anchor; the quarter before it tagged over two different spans,
        # with DIFFERENT values, and each span's own predecessor present. Two
        # real twelve-month windows, two different totals.
        return [
            eps("2023-09-26", "2023-12-25", 0.30, "2024-02-01"),
            eps("2023-10-01", "2023-12-31", 0.30, "2024-02-01"),
            eps("2023-12-26", "2024-03-31", 0.90, "2024-05-01"),
            eps("2024-01-01", "2024-03-31", 0.50, "2024-05-01"),
            eps("2024-04-01", "2024-06-30", 0.60, "2024-08-01"),
            eps("2024-07-01", "2024-09-30", 0.40, "2024-11-01"),
        ]

    def test_disagreeing_candidates_publish_nothing(self):
        results, skipped = compute_pe_ratio(
            {"diluted_eps": self._two_disagreeing_windows()},
            [price("2024-11-05", 100.0)], [],
        )
        self.assertEqual([r.end for r in results if r.end == "2024-09-30"], [])
        anchor = [s for s in skipped if s.end == "2024-09-30"]
        self.assertEqual(len(anchor), 1)
        self.assertEqual(anchor[0].condition, AMBIGUOUS_WINDOW)

    def test_the_abstention_names_both_figures_it_withheld(self):
        _results, skipped = compute_pe_ratio(
            {"diluted_eps": self._two_disagreeing_windows()},
            [price("2024-11-05", 100.0)], [],
        )
        anchor = [s for s in skipped if s.end == "2024-09-30"][0]
        # 0.30+0.50+0.60+0.40 = 1.80 -> 55.56; 0.30+0.90+0.60+0.40 = 2.20 -> 45.45
        self.assertIn("45.45", anchor.reason)
        self.assertIn("55.55", anchor.reason)
        self.assertIn("disagree", anchor.reason)

    def test_it_does_not_quietly_take_the_first_or_the_last(self):
        _results, skipped = compute_pe_ratio(
            {"diluted_eps": self._two_disagreeing_windows()},
            [price("2024-11-05", 100.0)], [],
        )
        reason = [s for s in skipped if s.end == "2024-09-30"][0].reason
        self.assertNotIn("the first", reason)
        self.assertIn("no one trailing-twelve-month P/E is established", reason)

    def _retagged_oldest_quarter(self, *, stale_variant: bool = False):
        # The shape every real re-tagging takes: ONE quarter recorded twice
        # with the same end and a start a few days apart. Both copies abut
        # the quarter after them, so two chains exist -- and because `end`
        # and `value` are the same in both, the two windows describe the same
        # twelve months with the same evidence.
        return [
            eps("2023-09-26", "2023-12-31", 0.30,
                "2027-02-01" if stale_variant else "2024-02-01"),
            eps("2023-10-01", "2023-12-31", 0.30, "2024-02-01"),
            eps("2024-01-01", "2024-03-31", 0.50, "2024-05-01"),
            eps("2024-04-01", "2024-06-30", 0.60, "2024-08-01"),
            eps("2024-07-01", "2024-09-30", 0.40, "2024-11-01"),
        ]

    def test_candidates_that_agree_on_the_figure_are_one_answer(self):
        # Abstaining here would delete a sound period for no reason: the two
        # chains publish an identical figure from identical evidence.
        results, _ = compute_pe_ratio(
            {"diluted_eps": self._retagged_oldest_quarter()},
            [price("2024-11-05", 100.0)], [],
        )
        anchored = [r for r in results if r.end == "2024-09-30"]
        self.assertEqual(len(anchored), 1)
        self.assertAlmostEqual(anchored[0].value, 100.0 / 1.80)

    def test_a_candidate_refused_while_another_computes_abstains(self):
        # Same shape, except one copy of the re-tagged quarter first became
        # public years later, so that window's price is stale and refused.
        # One chain has an answer and one does not, which means the filings
        # do not establish whether this period has a P/E.
        results, skipped = compute_pe_ratio(
            {"diluted_eps": self._retagged_oldest_quarter(stale_variant=True)},
            [price("2024-11-05", 100.0), price("2027-02-05", 100.0)], [],
        )
        self.assertEqual([r for r in results if r.end == "2024-09-30"], [])
        anchor = [s for s in skipped if s.end == "2024-09-30"][0]
        self.assertEqual(anchor.condition, AMBIGUOUS_WINDOW)
        self.assertIn("and the rest are refused", anchor.reason)


class WithdrawContestedPeriodsTests(unittest.TestCase):
    """The stage-wide net, which applies to all three valuation metrics.

    Price-to-Book and FCF Yield each emit per fact rather than per period
    end, so neither is structurally prevented from emitting twice. Neither
    does on the current universe, which makes this a guard and not a fix --
    and a guard needs its own tests, because nothing else exercises it."""

    def _metric(self, name="price_to_book", end="2024-12-31", value=1.0, **over):
        fields = dict(
            metric=name, label=name, period_type="Q", fiscal_year=2024, end=end,
            value=value, unit="ratio", inputs=(),
        )
        fields.update(over)
        return CalculatedMetric(**fields)

    def test_a_single_value_passes_through(self):
        kept, skipped = withdraw_contested_periods([self._metric()], [])
        self.assertEqual(len(kept), 1)
        self.assertEqual(skipped, [])

    def test_two_different_values_for_one_period_are_both_withdrawn(self):
        kept, skipped = withdraw_contested_periods(
            [self._metric(value=1.0), self._metric(value=2.0)], [],
        )
        self.assertEqual(kept, [])
        self.assertEqual(len(skipped), 1)
        self.assertEqual(skipped[0].condition, AMBIGUOUS_WINDOW)
        self.assertEqual(skipped[0].metric, "price_to_book")
        self.assertEqual(skipped[0].end, "2024-12-31")
        self.assertIn("both are withheld", skipped[0].reason)

    def test_identical_duplicates_collapse_without_a_gap(self):
        # Nothing is contested about the same figure twice.
        kept, skipped = withdraw_contested_periods(
            [self._metric(value=1.0), self._metric(value=1.0)], [],
        )
        self.assertEqual(len(kept), 1)
        self.assertEqual(skipped, [])

    def test_a_contested_period_does_not_affect_other_periods(self):
        kept, skipped = withdraw_contested_periods(
            [self._metric(value=1.0), self._metric(value=2.0),
             self._metric(end="2024-09-30", value=3.0)], [],
        )
        self.assertEqual([k.end for k in kept], ["2024-09-30"])
        self.assertEqual(len(skipped), 1)

    def test_a_contested_period_does_not_affect_other_metrics(self):
        kept, skipped = withdraw_contested_periods(
            [self._metric(value=1.0), self._metric(value=2.0),
             self._metric(name="fcf_yield", value=3.0)], [],
        )
        self.assertEqual([k.metric for k in kept], ["fcf_yield"])
        self.assertEqual([s.metric for s in skipped], ["price_to_book"])

    def test_existing_gaps_are_preserved(self):
        from src.calculations import SkipReason
        existing = SkipReason(
            metric="pe_ratio", period_label="FY2024", reason="r",
            reason_code="source_data_missing", period_type="FY",
        )
        _kept, skipped = withdraw_contested_periods([self._metric()], [existing])
        self.assertEqual(skipped, [existing])

    def test_differing_provenance_flags_alone_contest_the_period(self):
        # Two figures that agree numerically but disagree about what should
        # be disclosed alongside them are not one answer.
        kept, skipped = withdraw_contested_periods(
            [self._metric(), self._metric(provenance_flags=("x",))], [],
        )
        self.assertEqual(kept, [])
        self.assertEqual(len(skipped), 1)


class RealDuplicateRegressionTests(unittest.TestCase):
    """The exact period ends the post-implementation audit found publishing
    two P/E values, on the real filings.

    Each must now hold at most one value. Where the filings do not establish
    a twelve-month window, abstaining IS the fix -- six of these eight
    periods have no run of four consecutive quarters behind them in SEC's
    own data, and both figures previously published for them were wrong in
    different ways."""

    PUBLISHED_DUPLICATES = {
        ("SBUX", "2009-06-28"): (81.7097, 36.5962),
        ("INTC", "2009-06-27"): (27.6119, 64.3750),
        ("KO", "2010-10-01"): (20.2735, 17.6715),
        ("KO", "2011-07-01"): (17.6640, 19.5146),
        ("MELI", "2012-09-30"): (36.6923, 38.9045),
        ("PFE", "2011-07-03"): (23.2427, 17.0095),
        ("SBUX", "2013-03-31"): (36.9634, 30.6287),
        ("SBUX", "2013-06-30"): (35.9720, 35.0142),
    }

    @classmethod
    def setUpClass(cls):
        if not RAW_DIR.exists() or not any(RAW_DIR.glob("CIK*.json")):
            raise unittest.SkipTest("no raw SEC data in data/raw")
        cls.cache: dict[str, tuple] = {}

    def _pe_for(self, ticker: str):
        if ticker not in self.cache:
            raw = RAW_DIR / f"CIK{TICKER_TO_CIK[ticker]:010d}.json"
            prices_path = MARKET_DIR / f"{ticker}_prices.json"
            if not raw.exists() or not prices_path.exists():
                self.skipTest(f"no cached inputs for {ticker}")
            company_facts = json.loads(raw.read_text())
            facts_by_metric, _report = normalize_all(company_facts)
            prices = load_parsed_prices(prices_path)
            events = detect_basis_events(company_facts, prices)
            self.cache[ticker] = compute_pe_ratio(facts_by_metric, prices, events)
        return self.cache[ticker]

    def test_no_published_duplicate_period_holds_two_values_any_more(self):
        for (ticker, end), previously in sorted(self.PUBLISHED_DUPLICATES.items()):
            results, _skipped = self._pe_for(ticker)
            held = [r for r in results if r.period_type == "Q" and r.end == end]
            self.assertLessEqual(
                len(held), 1,
                f"{ticker} Q {end} still publishes {len(held)} values; "
                f"the tree held {previously}",
            )

    def test_every_withheld_duplicate_period_records_a_reason(self):
        # An abstention must be a statement, not a silence: these periods
        # had a number and now do not, so the engine owes an explanation.
        for ticker, end in sorted(self.PUBLISHED_DUPLICATES):
            results, skipped = self._pe_for(ticker)
            if any(r.period_type == "Q" and r.end == end for r in results):
                continue
            reasons = [s for s in skipped if s.period_type == "Q" and s.end == end]
            self.assertEqual(len(reasons), 1, f"{ticker} Q {end}")
            self.assertTrue(reasons[0].reason, f"{ticker} Q {end} has an empty reason")

    def test_sbux_2009_publishes_neither_8171_nor_3660(self):
        # The headline case. 81.71 came from a window that skipped the
        # quarter ending 2008-09-28 entirely; 36.60 counted the quarter
        # ending 2009-06-28 twice. SEC's data has no four consecutive
        # quarters ending 2009-06-28, so the honest output is none.
        results, skipped = self._pe_for("SBUX")
        held = [r for r in results if r.period_type == "Q" and r.end == "2009-06-28"]
        self.assertEqual(held, [])
        reason = [s for s in skipped
                  if s.period_type == "Q" and s.end == "2009-06-28"][0]
        self.assertEqual(reason.condition, NO_CONTIGUOUS_PREDECESSOR)

    def test_meli_2012_keeps_the_window_that_is_actually_contiguous(self):
        # The one duplicate period that DOES have a real twelve-month
        # window: 2011-10-01 through 2012-09-30, four quarters abutting
        # exactly. Positional formation could not see it, because the
        # re-tagged copy of the anchor sorts between the window's last two
        # quarters. Its value is neither of the two previously published.
        results, _skipped = self._pe_for("MELI")
        held = [r for r in results if r.period_type == "Q" and r.end == "2012-09-30"]
        self.assertEqual(len(held), 1)
        quarters = [i.end for i in held[0].inputs if i.metric == "diluted_eps"]
        self.assertEqual(
            quarters, ["2011-12-31", "2012-03-31", "2012-06-30", "2012-09-30"],
        )
        self.assertNotAlmostEqual(held[0].value, 36.6923, places=2)
        self.assertNotAlmostEqual(held[0].value, 38.9045, places=2)

    def test_intc_ko_and_pfe_abstain_rather_than_pick(self):
        for ticker, end in (("INTC", "2009-06-27"), ("KO", "2011-07-01"),
                            ("PFE", "2011-07-03")):
            results, _skipped = self._pe_for(ticker)
            held = [r for r in results if r.period_type == "Q" and r.end == end]
            self.assertEqual(held, [], f"{ticker} Q {end}")

    def test_no_period_end_anywhere_holds_two_values(self):
        """The universe-wide invariant, which is the actual requirement --
        the eight known cases are only the ones that had already surfaced."""
        for ticker in sorted(TICKER_TO_CIK):
            raw = RAW_DIR / f"CIK{TICKER_TO_CIK[ticker]:010d}.json"
            prices_path = MARKET_DIR / f"{ticker}_prices.json"
            if not raw.exists() or not prices_path.exists():
                continue
            results, _skipped = self._pe_for(ticker)
            seen: dict[tuple[str, str], int] = defaultdict(int)
            for result in results:
                seen[(result.period_type, result.end)] += 1
            repeated = {k: v for k, v in seen.items() if v > 1}
            self.assertEqual(repeated, {}, f"{ticker} publishes {repeated}")

    def test_every_published_window_really_is_four_consecutive_quarters(self):
        """Not just unique -- correct. Every quarterly P/E must name four
        distinct quarters, and the FY track exactly one period."""
        for ticker in sorted(TICKER_TO_CIK):
            raw = RAW_DIR / f"CIK{TICKER_TO_CIK[ticker]:010d}.json"
            if not raw.exists() or not (MARKET_DIR / f"{ticker}_prices.json").exists():
                continue
            results, _skipped = self._pe_for(ticker)
            for result in results:
                ends = [i.end for i in result.inputs if i.metric == "diluted_eps"]
                expected = 4 if result.period_type == "Q" else 1
                self.assertEqual(
                    len(ends), expected,
                    f"{ticker} {result.period_type} {result.end} has {len(ends)} quarters",
                )
                self.assertEqual(
                    len(set(ends)), expected,
                    f"{ticker} {result.period_type} {result.end} repeats a quarter",
                )


if __name__ == "__main__":
    unittest.main()
