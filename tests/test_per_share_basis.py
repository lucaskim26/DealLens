"""Milestone 15.12.1: every per-share input on the share basis of its price.

A per-share figure is on the basis in force when the filing that supplied it
was made (`filed`), and must be converted to the basis in force on the date
of the price it is combined with. EPS and share counts move opposite ways
across the same split.

Run with:
    python3 -m unittest discover -s tests
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.basis import (
    UNCONFIRMED_SPLIT_SIZED_EPS_RESTATEMENT,
    BasisEvent,
    basis_adjustment,
    unconfirmed_split_sized_restatement,
)
from src.market_data import MarketPrice
from src.models import CalculatedMetric, NormalizedFact
from src.valuation import compute_fcf_yield, compute_pe_ratio, compute_price_to_book

TEN_FOR_ONE = BasisEvent(date="2024-06-14", ratio=10.0, price_ratio=9.9, accessions=("split-accn",))
SEVEN = BasisEvent(date="2014-06-13", ratio=7.0, price_ratio=7.07, accessions=("a7",))
FOUR = BasisEvent(date="2020-09-04", ratio=4.0, price_ratio=3.9, accessions=("a4",))


def _fact(metric="diluted_eps", value=1.70, filed="2024-02-21", start="2023-01-30",
          end="2024-01-28", period_type="FY", fiscal_period="FY", fiscal_year=2024,
          original_value=None, original_filed=None, **overrides) -> NormalizedFact:
    fields = dict(
        metric=metric, label=metric, statement="income_statement", concept="C",
        unit="USD/shares", period_type=period_type, fiscal_year=fiscal_year,
        fiscal_period=fiscal_period, start=start, end=end, value=value, form="10-K",
        filed=filed, accession_number="LATEST", filing_fiscal_year=fiscal_year,
        filing_fiscal_period=fiscal_period,
        revision_type="material_restatement" if original_value is not None else "none",
        original_value=original_value, original_form="10-K" if original_value is not None else None,
        original_filed=original_filed,
        original_accession_number="FIRST" if original_value is not None else None,
    )
    fields.update(overrides)
    return NormalizedFact(**fields)


def _shares(value=100_000_000.0, **kw):
    return _fact(metric="diluted_shares_outstanding", value=value, **kw)


def _price(day, close):
    return MarketPrice(date=day, close=close)


class DirectionTests(unittest.TestCase):
    """The same 10:1 basis change, both inputs, both directions."""

    def test_eps_filed_before_split_priced_after_is_divided(self):
        adj = basis_adjustment(_fact(value=1.70, filed="2024-02-21"), [TEN_FOR_ONE], "2024-06-21")
        self.assertAlmostEqual(adj.comparable_value, 0.17)
        self.assertEqual(adj.reported_value, 1.70)

    def test_eps_restated_after_split_priced_before_is_multiplied(self):
        adj = basis_adjustment(_fact(value=0.17, filed="2025-02-26"), [TEN_FOR_ONE], "2024-02-23")
        self.assertAlmostEqual(adj.comparable_value, 1.70)

    def test_shares_filed_before_split_priced_after_are_multiplied(self):
        adj = basis_adjustment(_shares(value=100_000_000.0, filed="2024-02-21"), [TEN_FOR_ONE], "2024-06-21")
        self.assertAlmostEqual(adj.comparable_value, 1_000_000_000.0)

    def test_shares_restated_after_split_priced_before_are_divided(self):
        adj = basis_adjustment(_shares(value=1_000_000_000.0, filed="2025-02-26"), [TEN_FOR_ONE], "2024-02-23")
        self.assertAlmostEqual(adj.comparable_value, 100_000_000.0)

    def test_eps_and_shares_stay_consistent_with_each_other(self):
        # Net income = EPS x shares must not change under a basis conversion.
        eps = basis_adjustment(_fact(value=1.70, filed="2024-02-21"), [TEN_FOR_ONE], "2024-06-21")
        shares = basis_adjustment(_shares(value=100_000_000.0, filed="2024-02-21"), [TEN_FOR_ONE], "2024-06-21")
        self.assertAlmostEqual(eps.comparable_value * shares.comparable_value, 1.70 * 100_000_000.0, places=0)

    def test_several_splits_compound(self):
        adj = basis_adjustment(_fact(value=0.10, filed="2021-10-29", start="2012-09-30",
                                     end="2013-09-28"), [SEVEN, FOUR], "2013-11-01")
        self.assertAlmostEqual(adj.comparable_value, 2.80)

    def test_non_per_share_metric_is_rejected(self):
        with self.assertRaises(ValueError):
            basis_adjustment(_fact(metric="net_income"), [TEN_FOR_ONE], "2024-06-21")


class WhichBasisTests(unittest.TestCase):

    def test_basis_is_the_selected_filing_not_the_original_filing(self):
        # NVDA-shaped: 1.74 first filed pre-split, 0.17 restated post-split;
        # priced at the original filing. The value in use is the RESTATED
        # one, so it must be multiplied back -- an original_filed basis would
        # see no split between 2024-02-21 and 2024-02-23 and leave it at 0.17.
        fact = _fact(value=0.17, filed="2025-02-26", original_value=1.74, original_filed="2024-02-21")
        adj = basis_adjustment(fact, [TEN_FOR_ONE], "2024-02-23")
        self.assertIsNotNone(adj)
        self.assertAlmostEqual(adj.comparable_value, 1.70)
        self.assertEqual(adj.basis_from, "2025-02-26")

    def test_period_end_is_not_the_basis(self):
        # NKE-shaped: the quarter ended before the split but was filed after
        # it, so it is already post-split; a post-split price needs nothing.
        # M15.10's period-end basis divided this by 2.
        split = BasisEvent(date="2012-12-28", ratio=2.0, price_ratio=2.0, accessions=("n",))
        fact = _shares(value=900_000_000.0, start="2012-09-01", end="2012-11-30", filed="2013-01-09",
                       period_type="Q", fiscal_period="Q2")
        self.assertIsNone(basis_adjustment(fact, [split], "2013-01-11"))

    def test_no_split_between_filing_and_price_means_no_adjustment(self):
        self.assertIsNone(basis_adjustment(_fact(filed="2024-02-21"), [TEN_FOR_ONE], "2024-02-23"))


class SpanTests(unittest.TestCase):
    SPANNING = dict(start="2024-04-29", end="2024-07-28", filed="2024-08-28",
                    period_type="Q", fiscal_period="Q2")

    def test_eps_for_a_period_containing_the_split_is_adjusted(self):
        adj = basis_adjustment(_fact(value=0.67, **self.SPANNING), [TEN_FOR_ONE], "2024-06-07")
        self.assertIsNotNone(adj)
        self.assertTrue(adj.period_spans_event)
        self.assertAlmostEqual(adj.comparable_value, 6.70)

    def test_share_count_for_a_period_containing_the_split_is_still_refused(self):
        # M15.10's span guard is unchanged for share counts.
        self.assertIsNone(basis_adjustment(_shares(**self.SPANNING), [TEN_FOR_ONE], "2024-06-07"))


class UnconfirmedRestatementTests(unittest.TestCase):
    KO = dict(value=1.85, filed="2014-02-27", original_value=3.69, original_filed="2012-02-23",
              start="2011-01-01", end="2011-12-31")

    def test_split_sized_restatement_without_event_priced_before_it_is_flagged(self):
        self.assertAlmostEqual(unconfirmed_split_sized_restatement(_fact(**self.KO), [], "2012-02-24"),
                               3.69 / 1.85)

    def test_price_after_the_restating_filing_is_not_flagged(self):
        self.assertIsNone(unconfirmed_split_sized_restatement(_fact(**self.KO), [], "2014-02-28"))

    def test_upward_restatement_is_flagged_too(self):
        fact = _fact(value=-0.04, filed="2019-02-08", original_value=-0.08, original_filed="2017-05-08")
        self.assertAlmostEqual(unconfirmed_split_sized_restatement(fact, [], "2017-05-12"), 2.0)

    def test_restatement_below_split_size_is_not_flagged(self):
        fact = _fact(value=2.00, filed="2014-02-27", original_value=3.00, original_filed="2012-02-23")
        self.assertIsNone(unconfirmed_split_sized_restatement(fact, [], "2012-02-24"))

    def test_confirmed_event_between_filings_is_not_flagged(self):
        fact = _fact(value=0.17, filed="2025-02-26", original_value=1.74, original_filed="2024-02-21")
        self.assertIsNone(unconfirmed_split_sized_restatement(fact, [TEN_FOR_ONE], "2024-02-23"))

    def test_unrevised_fact_is_not_flagged(self):
        self.assertIsNone(unconfirmed_split_sized_restatement(_fact(), [], "2024-02-23"))


class ValuationIntegrationTests(unittest.TestCase):

    def test_pe_divides_price_by_eps_on_the_price_basis(self):
        facts = {"diluted_eps": [_fact(value=0.17, filed="2025-02-26", original_value=1.74,
                                       original_filed="2024-02-21")]}
        results, skipped = compute_pe_ratio(facts, [_price("2024-02-23", 785.0)], [TEN_FOR_ONE])
        self.assertEqual(skipped, [])
        self.assertAlmostEqual(results[0].value, 785.0 / 1.70)
        # The reported EPS is what the output records as its input.
        self.assertEqual(results[0].inputs[0].value, 0.17)

    def test_pe_without_events_is_unchanged(self):
        facts = {"diluted_eps": [_fact(value=1.70, filed="2024-02-21")]}
        results, _ = compute_pe_ratio(facts, [_price("2024-02-23", 785.0)])
        self.assertAlmostEqual(results[0].value, 785.0 / 1.70)

    def test_ttm_window_adjusts_each_quarter_on_its_own_filing(self):
        quarters = [
            # Filed before the split with a pre-split value: 6.00 -> 0.60.
            _fact(value=6.00, filed="2024-05-29", start="2023-10-30", end="2024-01-28",
                  period_type="Q", fiscal_period="Q4"),
            # Filed after the split: already on the post-split basis.
            _fact(value=0.60, filed="2024-06-20", start="2024-01-29", end="2024-04-28",
                  period_type="Q", fiscal_period="Q1", fiscal_year=2025),
            _fact(value=0.67, filed="2024-08-28", start="2024-04-29", end="2024-07-28",
                  period_type="Q", fiscal_period="Q2", fiscal_year=2025),
            _fact(value=0.78, filed="2024-11-20", start="2024-07-29", end="2024-10-27",
                  period_type="Q", fiscal_period="Q3", fiscal_year=2025),
        ]
        results, skipped = compute_pe_ratio({"diluted_eps": quarters}, [_price("2024-11-22", 141.0)],
                                            [TEN_FOR_ONE])
        # Milestone 16.2: exactly one period can anchor a twelve-month window
        # here -- the last. The three before it have fewer than four
        # consecutive quarters behind them and now say so, where previously
        # they produced nothing and recorded nothing.
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].end, "2024-10-27")
        self.assertEqual(
            [(s.end, s.condition) for s in skipped],
            [("2024-01-28", "ttm_window_no_contiguous_predecessor"),
             ("2024-04-28", "ttm_window_no_contiguous_predecessor"),
             ("2024-07-28", "ttm_window_no_contiguous_predecessor")],
        )
        self.assertAlmostEqual(results[0].value, 141.0 / (0.60 + 0.60 + 0.67 + 0.78))

    def test_pe_unconfirmed_split_sized_restatement_is_a_gap(self):
        facts = {"diluted_eps": [_fact(value=1.85, filed="2014-02-27", original_value=3.69,
                                       original_filed="2012-02-23", start="2011-01-01",
                                       end="2011-12-31", fiscal_year=2011)]}
        results, skipped = compute_pe_ratio(facts, [_price("2012-02-24", 68.9)], [])
        self.assertEqual(results, [])
        gap = skipped[0].to_evidence_gap()
        self.assertEqual(gap.condition, UNCONFIRMED_SPLIT_SIZED_EPS_RESTATEMENT)
        self.assertAlmostEqual(gap.observed_value, 3.69 / 1.85)
        self.assertIn("no split is confirmed", gap.detail)

    def _pb_facts(self):
        split = BasisEvent(date="2015-04-10", ratio=2.0, price_ratio=2.0, accessions=("s",))
        facts = {
            "shareholders_equity": [_fact(metric="shareholders_equity", value=5_000_000.0, start=None,
                                          end="2015-03-29", period_type="instant-Q", fiscal_period="Q2",
                                          fiscal_year=2015, filed="2015-04-28")],
            "diluted_shares_outstanding": [_shares(value=1_000_000.0, start="2014-12-29", end="2015-03-29",
                                                   period_type="Q", fiscal_period="Q2", fiscal_year=2015,
                                                   filed="2015-04-28")],
        }
        return facts, split

    def test_pb_uses_price_date_basis_when_split_precedes_the_price(self):
        # SBUX-shaped: split 2015-04-10, filed 2015-04-28, so shares are
        # already post-split and a post-split price needs no conversion.
        facts, split = self._pb_facts()
        results, skipped = compute_price_to_book(facts, [_price("2015-05-01", 50.0)], [split])
        self.assertEqual(skipped, [])
        self.assertAlmostEqual(results[0].value, 50.0 * 1_000_000.0 / 5_000_000.0)

    def test_fcf_yield_converts_shares_to_price_basis(self):
        split = BasisEvent(date="2015-04-10", ratio=2.0, price_ratio=2.0, accessions=("s",))
        facts = {
            "cash_flow_from_operations": [_fact(metric="cash_flow_from_operations", value=900.0,
                                                start="2014-01-01", end="2014-12-31",
                                                fiscal_year=2014, filed="2015-02-15")],
            "diluted_shares_outstanding": [_shares(value=1_000.0, start="2014-01-01", end="2014-12-31",
                                                   fiscal_year=2014, filed="2015-02-15")],
        }
        calculated = {"free_cash_flow": [CalculatedMetric(
            metric="free_cash_flow", label="FCF", period_type="FY", fiscal_year=2014,
            end="2014-12-31", value=900.0, unit="USD", inputs=())]}
        # A split lands before the first available price: shares filed on
        # the pre-split basis must be doubled to meet it.
        results, skipped = compute_fcf_yield(facts, calculated, [_price("2015-04-17", 10.0)], [split])
        self.assertEqual(skipped, [])
        self.assertAlmostEqual(results[0].value, 900.0 / (10.0 * 2_000.0))


if __name__ == "__main__":
    unittest.main()
