"""Milestone 16.2: does a confirmed corporate action explain this
restatement?

Run with:
    python3 -m unittest discover -s tests

WHY THIS FILE EXISTS
--------------------
Milestone 16.1 disclosed "a materially restated value paired with a price
that predates the restating filing" and excused the subset it believed a
stock split explained. It decided that with the wrong test:

    if fact.metric in _PER_SHARE_INPUTS and (
        basis_adjustment(fact, basis_events, price_date) is not None
    ):
        continue   # "a confirmed event explains it"

`basis_adjustment` answers "does this value need converting to match this
price?". That is not the same question, and the audit measured it going
wrong in both directions: 20 outputs excused where a confirmed split had
nothing to do with the restatement, and 104 condemned where one did.

So the tests below are organised around the four things a corporate action
must demonstrate before it is allowed to explain anything -- a real
confirmed event, in the window between the two filings, on a figure a split
re-denominates, by the matching amount in the matching direction -- and
around the two inferences that are explicitly refused:

    a split-sized ratio is not evidence of a split
    a basis conversion is not evidence that a restatement was one

The tolerance is tested at its boundary on purpose. A threshold nobody has
probed is a number somebody picked.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.basis import (
    RESTATEMENT_EXPLAINED_BY_SPLIT,
    RESTATEMENT_EXPLAINED_BY_SPLIT_SEQUENCE,
    RESTATEMENT_INDETERMINATE,
    RESTATEMENT_NOT_APPLICABLE,
    RESTATEMENT_UNEXPLAINED,
    _RESTATEMENT_RATIO_TOLERANCE,
    BasisEvent,
    basis_adjustment,
    classify_restatement,
    detect_basis_events,
)
from src.companies import TICKER_TO_CIK
from src.market_data import load_parsed_prices
from src.normalize import normalize_all

ROOT = Path(__file__).parent.parent
RAW_DIR = ROOT / "data" / "raw"
MARKET_DIR = ROOT / "data" / "market"

# A confirmed 7:1 split: a filer-asserted ratio corroborated by an
# independently measured price discontinuity. AAPL's, in June 2014.
SEVEN_FOR_ONE = BasisEvent(
    date="2014-06-13", ratio=7.0, price_ratio=6.98, accessions=("0000320193-14-000070",),
)
TWO_FOR_ONE = BasisEvent(
    date="2013-01-15", ratio=2.0, price_ratio=1.99, accessions=("0000000000-13-000001",),
)


def restated(
    *, metric="diluted_eps", original=14.0, value=2.0,
    original_filed="2012-10-31", filed="2014-10-27", **overrides,
):
    """A materially restated fact. Every field a classification reads is
    explicit, because every one of them can change the verdict."""
    from src.models import NormalizedFact
    fields = dict(
        metric=metric, label=metric, statement="income_statement",
        concept="Concept", unit="USD/shares", period_type="FY",
        fiscal_year=2012, fiscal_period="FY",
        start="2011-10-01", end="2012-09-29",
        value=value, form="10-K", filed=filed,
        accession_number="0000000000-00-000000",
        filing_fiscal_year=None, filing_fiscal_period=None,
        revision_type="material_restatement",
        original_value=original, original_form="10-K",
        original_filed=original_filed,
        original_accession_number="0000000000-00-000001",
    )
    fields.update(overrides)
    return NormalizedFact(**fields)


PRE_RESTATEMENT_PRICE = "2012-11-02"  # after original_filed, before filed


class CandidacyTests(unittest.TestCase):
    """What is not a case at all. These must be distinguishable from
    "explained", because "nothing happened here" and "something happened and
    is accounted for" are different statements."""

    def test_an_unrevised_value_is_not_applicable(self):
        fact = restated(revision_type="none", original_value=None, original_filed=None)
        verdict = classify_restatement(fact, [SEVEN_FOR_ONE], PRE_RESTATEMENT_PRICE)
        self.assertEqual(verdict.classification, RESTATEMENT_NOT_APPLICABLE)
        self.assertFalse(verdict.needs_disclosure)

    def test_a_restatement_with_no_earlier_filing_recorded_is_not_applicable(self):
        fact = restated(original_filed=None)
        verdict = classify_restatement(fact, [SEVEN_FOR_ONE], PRE_RESTATEMENT_PRICE)
        self.assertEqual(verdict.classification, RESTATEMENT_NOT_APPLICABLE)

    def test_a_price_after_the_restating_filing_is_not_applicable(self):
        # Both sides carry whatever basis that filing used, so there is
        # nothing inconsistent to disclose.
        verdict = classify_restatement(restated(), [SEVEN_FOR_ONE], "2015-01-05")
        self.assertEqual(verdict.classification, RESTATEMENT_NOT_APPLICABLE)
        self.assertFalse(verdict.needs_disclosure)

    def test_a_price_on_the_day_of_the_restating_filing_is_not_applicable(self):
        verdict = classify_restatement(restated(), [SEVEN_FOR_ONE], "2014-10-27")
        self.assertEqual(verdict.classification, RESTATEMENT_NOT_APPLICABLE)


class ExplainedBySplitTests(unittest.TestCase):

    def test_a_per_share_amount_divided_by_the_confirmed_ratio_is_explained(self):
        # AAPL's fiscal 2012 EPS: 44.15 restated to 6.31 across a 7:1 split.
        fact = restated(original=44.15, value=6.31)
        verdict = classify_restatement(fact, [SEVEN_FOR_ONE], PRE_RESTATEMENT_PRICE)
        self.assertEqual(verdict.classification, RESTATEMENT_EXPLAINED_BY_SPLIT)
        self.assertFalse(verdict.needs_disclosure)
        self.assertIn("7:1 on 2014-06-13", verdict.detail)
        self.assertIn("economic meaning is unchanged", verdict.detail)

    def test_a_share_count_multiplied_by_the_confirmed_ratio_is_explained(self):
        # The opposite semantics: a count scales WITH the ratio.
        fact = restated(
            metric="diluted_shares_outstanding", unit="shares",
            original=939_172_000, value=6_574_204_000,
        )
        verdict = classify_restatement(fact, [SEVEN_FOR_ONE], PRE_RESTATEMENT_PRICE)
        self.assertEqual(verdict.classification, RESTATEMENT_EXPLAINED_BY_SPLIT)

    def test_rounding_in_a_two_decimal_eps_does_not_break_the_match(self):
        # NVDA's worst real case: 1.74 restated to 0.17 across 10:1, where
        # the exact 0.174 rounds away. 2.35% out, and still a split.
        ten = BasisEvent("2013-07-20", 10.0, 9.97, ("a",))
        fact = restated(original=1.74, value=0.17)
        verdict = classify_restatement(fact, [ten], PRE_RESTATEMENT_PRICE)
        self.assertEqual(verdict.classification, RESTATEMENT_EXPLAINED_BY_SPLIT)
        # 2.35% out, which is the worst real case and comfortably inside.
        self.assertAlmostEqual(verdict.expected_value, 0.174)

    def test_a_negative_per_share_amount_shrinks_in_magnitude(self):
        # A loss-making quarter: -3.50 to -0.50 across 7:1. The value rose
        # numerically and shrank in magnitude, which is the split's doing.
        fact = restated(original=-3.50, value=-0.50)
        verdict = classify_restatement(fact, [SEVEN_FOR_ONE], PRE_RESTATEMENT_PRICE)
        self.assertEqual(verdict.classification, RESTATEMENT_EXPLAINED_BY_SPLIT)

    def test_two_confirmed_splits_between_the_filings_compose(self):
        fact = restated(original=14.0, value=1.0)  # 7 x 2
        verdict = classify_restatement(
            fact, [SEVEN_FOR_ONE, TWO_FOR_ONE], PRE_RESTATEMENT_PRICE,
        )
        self.assertEqual(
            verdict.classification, RESTATEMENT_EXPLAINED_BY_SPLIT_SEQUENCE,
        )
        self.assertFalse(verdict.needs_disclosure)
        self.assertIn("7:1", verdict.detail)
        self.assertIn("2:1", verdict.detail)


class UnexplainedTests(unittest.TestCase):

    def test_no_confirmed_action_in_the_window_is_unexplained(self):
        verdict = classify_restatement(restated(original=6.29, value=9.08), [],
                                       PRE_RESTATEMENT_PRICE)
        self.assertEqual(verdict.classification, RESTATEMENT_UNEXPLAINED)
        self.assertTrue(verdict.needs_disclosure)
        self.assertIn("no confirmed corporate action", verdict.detail)

    def test_a_split_sized_ratio_is_not_evidence_of_a_split(self):
        # KO restated its EPS exactly 2:1 in 2012 and never tagged a split.
        # An exact doubling is not proof; it is an unexplained doubling.
        verdict = classify_restatement(
            restated(original=4.0, value=2.0), [], PRE_RESTATEMENT_PRICE,
        )
        self.assertEqual(verdict.classification, RESTATEMENT_UNEXPLAINED)

    def test_an_action_before_the_first_filing_does_not_explain_anything(self):
        # It had already happened when the original figure was filed, so
        # that figure already carried its basis.
        early = BasisEvent("2012-01-10", 7.0, 6.98, ("a",))
        verdict = classify_restatement(
            restated(original=44.15, value=6.31), [early], PRE_RESTATEMENT_PRICE,
        )
        self.assertEqual(verdict.classification, RESTATEMENT_UNEXPLAINED)

    def test_an_action_after_the_restating_filing_does_not_explain_anything(self):
        late = BasisEvent("2016-05-10", 7.0, 6.98, ("a",))
        verdict = classify_restatement(
            restated(original=44.15, value=6.31), [late], PRE_RESTATEMENT_PRICE,
        )
        self.assertEqual(verdict.classification, RESTATEMENT_UNEXPLAINED)

    def test_a_total_is_not_something_a_split_re_denominates(self):
        # NKE's cash flow from operations moved 1.7% while a confirmed 2:1
        # split sat in the window. A split does not touch a total, so the
        # split explains none of it -- however convenient the coincidence.
        fact = restated(
            metric="cash_flow_from_operations", unit="USD",
            statement="cash_flow", original=1_899_000_000, value=1_932_000_000,
        )
        verdict = classify_restatement(fact, [TWO_FOR_ONE], PRE_RESTATEMENT_PRICE)
        self.assertEqual(verdict.classification, RESTATEMENT_UNEXPLAINED)
        self.assertIn("is a total", verdict.detail)

    def test_a_total_restated_by_exactly_the_split_ratio_is_still_unexplained(self):
        # The strongest form of the previous test: even an exact 2x match on
        # a total is not a re-denomination, because a split cannot halve a
        # company's equity.
        fact = restated(
            metric="shareholders_equity", unit="USD", statement="balance_sheet",
            period_type="instant-FY", start=None,
            original=20_000_000_000, value=10_000_000_000,
        )
        verdict = classify_restatement(fact, [TWO_FOR_ONE], PRE_RESTATEMENT_PRICE)
        self.assertEqual(verdict.classification, RESTATEMENT_UNEXPLAINED)

    def test_a_sign_change_is_unexplained_because_no_split_flips_a_sign(self):
        # AMD's real shape: diluted EPS restated from +0.06 to -0.02.
        verdict = classify_restatement(
            restated(original=0.06, value=-0.02), [SEVEN_FOR_ONE], PRE_RESTATEMENT_PRICE,
        )
        self.assertEqual(verdict.classification, RESTATEMENT_UNEXPLAINED)
        self.assertIn("changing sign", verdict.detail)

    def test_the_wrong_direction_for_a_per_share_amount_is_unexplained(self):
        # A forward split makes a per-share amount smaller. This one grew.
        verdict = classify_restatement(
            restated(original=6.31, value=44.15), [SEVEN_FOR_ONE], PRE_RESTATEMENT_PRICE,
        )
        self.assertEqual(verdict.classification, RESTATEMENT_UNEXPLAINED)
        self.assertIn("the wrong way", verdict.detail)

    def test_the_wrong_direction_for_a_share_count_is_unexplained(self):
        verdict = classify_restatement(
            restated(metric="diluted_shares_outstanding", unit="shares",
                     original=6_574_204_000, value=939_172_000),
            [SEVEN_FOR_ONE], PRE_RESTATEMENT_PRICE,
        )
        self.assertEqual(verdict.classification, RESTATEMENT_UNEXPLAINED)
        self.assertIn("the wrong way", verdict.detail)

    def test_the_abstention_says_what_the_action_would_have_produced(self):
        verdict = classify_restatement(
            restated(original=44.15, value=20.0), [SEVEN_FOR_ONE], PRE_RESTATEMENT_PRICE,
        )
        self.assertEqual(verdict.classification, RESTATEMENT_UNEXPLAINED)
        self.assertIn("6.30714", verdict.detail)  # 44.15 / 7
        self.assertAlmostEqual(verdict.expected_value, 44.15 / 7)


class ToleranceBoundaryTests(unittest.TestCase):
    """The threshold, probed from both sides.

    Measured on the current universe, every genuine re-denomination agrees
    to within 2.4% and the nearest non-match is 49% out, so nothing real
    sits near this line. These tests put something there deliberately."""

    def _verdict_at(self, relative_error: float):
        expected = 44.15 / 7
        return classify_restatement(
            restated(original=44.15, value=expected * (1 + relative_error)),
            [SEVEN_FOR_ONE], PRE_RESTATEMENT_PRICE,
        )

    def test_just_inside_the_tolerance_is_explained(self):
        verdict = self._verdict_at(_RESTATEMENT_RATIO_TOLERANCE * 0.99)
        self.assertEqual(verdict.classification, RESTATEMENT_EXPLAINED_BY_SPLIT)

    def test_just_outside_the_tolerance_is_unexplained(self):
        verdict = self._verdict_at(_RESTATEMENT_RATIO_TOLERANCE * 1.01)
        self.assertEqual(verdict.classification, RESTATEMENT_UNEXPLAINED)

    def test_exactly_at_the_tolerance_is_explained(self):
        # The comparison is `>` the tolerance, so the boundary is inclusive.
        # Stated here because "which side is the edge on" is exactly the
        # kind of thing that drifts silently. Figures chosen so the
        # arithmetic is exact in binary floating point -- 70/7 = 10.0 and
        # 0.10 x 10.0 = 1.0 -- rather than asserting on rounding luck.
        verdict = classify_restatement(
            restated(original=70.0, value=11.0), [SEVEN_FOR_ONE], PRE_RESTATEMENT_PRICE,
        )
        self.assertEqual(verdict.expected_value, 10.0)
        self.assertEqual(verdict.classification, RESTATEMENT_EXPLAINED_BY_SPLIT)

    def test_the_tolerance_is_far_tighter_than_the_price_jump_tolerance(self):
        from src.basis import _RATIO_TOLERANCE
        self.assertLess(_RESTATEMENT_RATIO_TOLERANCE, _RATIO_TOLERANCE)


class IndeterminateTests(unittest.TestCase):

    def test_a_restatement_from_zero_cannot_be_compared(self):
        verdict = classify_restatement(
            restated(original=0.0, value=2.0), [SEVEN_FOR_ONE], PRE_RESTATEMENT_PRICE,
        )
        self.assertEqual(verdict.classification, RESTATEMENT_INDETERMINATE)
        self.assertTrue(verdict.needs_disclosure)

    def test_a_restatement_to_zero_cannot_be_compared(self):
        verdict = classify_restatement(
            restated(original=2.0, value=0.0), [SEVEN_FOR_ONE], PRE_RESTATEMENT_PRICE,
        )
        self.assertEqual(verdict.classification, RESTATEMENT_INDETERMINATE)

    def test_being_unable_to_classify_still_requires_disclosure(self):
        # "We cannot tell" is a disclosure. Treating it as a pass would hide
        # the limitation entirely, which is the failure mode this whole
        # milestone exists to correct.
        verdict = classify_restatement(
            restated(original=0.0, value=2.0), [], PRE_RESTATEMENT_PRICE,
        )
        self.assertTrue(verdict.needs_disclosure)


class NotTheOldTestTests(unittest.TestCase):
    """The two inferences the redesign refuses, stated as tests so they
    cannot be reintroduced quietly."""

    def test_a_basis_conversion_does_not_prove_the_restatement_was_one(self):
        # The exact failure the audit found. A confirmed split sits between
        # the price and the filing, so `basis_adjustment` returns a
        # conversion -- and the restatement, 1.017x, has nothing to do with
        # it. The old rule read the conversion as proof and excused this.
        fact = restated(
            metric="diluted_eps", original=2.034, value=2.0,
            original_filed="2012-10-31", filed="2014-10-27",
        )
        self.assertIsNotNone(
            basis_adjustment(fact, [SEVEN_FOR_ONE], PRE_RESTATEMENT_PRICE),
            "fixture no longer reproduces the condition the old rule keyed on",
        )
        verdict = classify_restatement(fact, [SEVEN_FOR_ONE], PRE_RESTATEMENT_PRICE)
        self.assertEqual(verdict.classification, RESTATEMENT_UNEXPLAINED)

    def test_an_explained_restatement_is_explained_whatever_the_conversion_says(self):
        # And the mirror. The old rule excluded on the conversion's
        # existence; this one includes on the restatement's own evidence,
        # which is what makes the two independent.
        fact = restated(original=44.15, value=6.31)
        verdict = classify_restatement(fact, [SEVEN_FOR_ONE], PRE_RESTATEMENT_PRICE)
        self.assertEqual(verdict.classification, RESTATEMENT_EXPLAINED_BY_SPLIT)
        self.assertFalse(verdict.needs_disclosure)


class RealDataClassificationTests(unittest.TestCase):
    """On the actual filings: the cases the audit named, and universe-wide
    invariants about what the rule may and may not conclude."""

    @classmethod
    def setUpClass(cls):
        if not RAW_DIR.exists() or not any(RAW_DIR.glob("CIK*.json")):
            raise unittest.SkipTest("no raw SEC data in data/raw")
        cls.cache: dict[str, tuple] = {}

    def _company(self, ticker):
        if ticker not in self.cache:
            raw = RAW_DIR / f"CIK{TICKER_TO_CIK[ticker]:010d}.json"
            prices_path = MARKET_DIR / f"{ticker}_prices.json"
            if not raw.exists() or not prices_path.exists():
                self.skipTest(f"no cached inputs for {ticker}")
            company_facts = json.loads(raw.read_text())
            facts_by_metric, _r = normalize_all(company_facts)
            prices = load_parsed_prices(prices_path)
            self.cache[ticker] = (
                facts_by_metric, detect_basis_events(company_facts, prices),
            )
        return self.cache[ticker]

    def _fact(self, ticker, metric, period_type, end):
        facts_by_metric, events = self._company(ticker)
        matches = [
            f for f in facts_by_metric.get(metric, [])
            if f.period_type == period_type and f.end == end
        ]
        self.assertTrue(matches, f"{ticker} {metric} {period_type} {end} not found")
        return matches[0], events

    def test_apples_seven_for_one_split_explains_its_eps_restatement(self):
        fact, events = self._fact("AAPL", "diluted_eps", "FY", "2012-09-29")
        verdict = classify_restatement(fact, events, "2012-11-02")
        self.assertEqual(verdict.classification, RESTATEMENT_EXPLAINED_BY_SPLIT)
        self.assertFalse(verdict.needs_disclosure)

    def test_nikes_cash_flow_restatement_is_not_explained_by_its_split(self):
        fact, events = self._fact("NKE", "cash_flow_from_operations", "FY", "2012-05-31")
        self.assertEqual(fact.revision_type, "material_restatement")
        verdict = classify_restatement(fact, events, "2012-07-20")
        self.assertEqual(verdict.classification, RESTATEMENT_UNEXPLAINED)
        self.assertTrue(verdict.needs_disclosure)

    def test_a_confirmed_event_is_always_corroborated_by_a_price_move(self):
        # The "real corporate-action event" requirement, on the data: every
        # event the engine will accept as an explanation carries both a
        # filer assertion and an independent price discontinuity.
        for ticker in sorted(TICKER_TO_CIK):
            if not (RAW_DIR / f"CIK{TICKER_TO_CIK[ticker]:010d}.json").exists():
                continue
            if not (MARKET_DIR / f"{ticker}_prices.json").exists():
                continue
            _facts, events = self._company(ticker)
            for event in events:
                self.assertTrue(event.accessions, f"{ticker} {event.date}")
                self.assertGreater(event.ratio, 1.0)
                self.assertGreater(event.price_ratio, 1.0)

    def test_no_explained_verdict_rests_on_a_loose_ratio_match(self):
        """Universe-wide: every restatement the engine calls explained
        agrees with its action to far better than the tolerance allows.

        This is the evidence that the threshold is not doing hidden work.
        If a future data refresh produces a match that only just clears it,
        this fails and the tolerance gets looked at again rather than
        quietly carrying a judgement call."""
        worst = 0.0
        for ticker in sorted(TICKER_TO_CIK):
            if not (RAW_DIR / f"CIK{TICKER_TO_CIK[ticker]:010d}.json").exists():
                continue
            if not (MARKET_DIR / f"{ticker}_prices.json").exists():
                continue
            facts_by_metric, events = self._company(ticker)
            if not events:
                continue
            for facts in facts_by_metric.values():
                for fact in facts:
                    if fact.original_filed is None:
                        continue
                    verdict = classify_restatement(fact, events, fact.original_filed)
                    if verdict.classification not in (
                        RESTATEMENT_EXPLAINED_BY_SPLIT,
                        RESTATEMENT_EXPLAINED_BY_SPLIT_SEQUENCE,
                    ):
                        continue
                    relative = abs(fact.value - verdict.expected_value) / abs(
                        verdict.expected_value
                    )
                    worst = max(worst, relative)
        self.assertLess(
            worst, 0.05,
            f"an 'explained' verdict is {worst:.1%} out, close enough to the "
            f"{_RESTATEMENT_RATIO_TOLERANCE:.0%} tolerance that the threshold is "
            f"deciding the answer",
        )


if __name__ == "__main__":
    unittest.main()
