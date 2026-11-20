"""Milestone 15.12: a period is priced when its figures first became public,
and not at all when no contemporaneous price exists.

Run with:
    python3 -m unittest discover -s tests
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.market_data import MarketPrice, find_price_on_or_after
from src.models import (
    PROVENANCE_FLAGS,
    RESTATED_VALUE_PRE_RESTATEMENT_PRICE as FLAG,
    CalculatedMetric,
    Derivation,
    DerivationOperand,
    NormalizedFact,
)
from src.price_vintage import (
    PRICE_VINTAGE_MAX_DAYS,
    STALE_PRICE_VINTAGE,
    first_public_date,
    select_price,
)
from src.valuation import compute_fcf_yield, compute_pe_ratio, compute_price_to_book


def _fact(metric="diluted_eps", period_type="FY", fiscal_year=2024, fiscal_period="FY",
          start="2024-01-01", end="2024-12-31", value=2.0, filed="2025-02-15",
          original_filed=None, **overrides) -> NormalizedFact:
    fields = dict(
        metric=metric, label=metric, statement="income_statement", concept="TestConcept",
        unit="USD", period_type=period_type, fiscal_year=fiscal_year,
        fiscal_period=fiscal_period, start=start, end=end, value=value,
        form="10-K", filed=filed, accession_number="LATEST",
        filing_fiscal_year=fiscal_year, filing_fiscal_period=fiscal_period,
        revision_type="material_restatement" if original_filed else "none",
        original_value=value * 0.9 if original_filed else None,
        original_form="10-K" if original_filed else None,
        original_filed=original_filed,
        original_accession_number="FIRST" if original_filed else None,
    )
    fields.update(overrides)
    return NormalizedFact(**fields)


def _price(day, close=100.0) -> MarketPrice:
    return MarketPrice(date=day, close=close)


def _price_date(result: CalculatedMetric) -> str:
    return next(i.end for i in result.inputs if i.metric == "market_price")


# Prices around a restatement: one just after the first filing, one just
# after the restating filing two years later, and one ON the period end.
_PRICES = [
    _price("2024-12-31", 50.0),
    _price("2025-02-17", 100.0),
    _price("2027-02-19", 300.0),
]


class FirstPublicDateTests(unittest.TestCase):

    def test_restated_fact_is_public_from_its_original_filing(self):
        fact = _fact(filed="2027-02-15", original_filed="2025-02-15")
        self.assertEqual(first_public_date(fact), "2025-02-15")

    def test_fact_without_original_filing_falls_back_to_filed(self):
        self.assertEqual(first_public_date(_fact(filed="2025-02-15")), "2025-02-15")

    def test_derived_fact_falls_back_to_filed(self):
        operand = DerivationOperand(role="minuend", period_type="FY", fiscal_period="FY",
                                    end="2024-12-31", value=8.0, accession_number="X",
                                    revision_type="none")
        derived = _fact(period_type="Q", fiscal_period="Q4", start="2024-10-01",
                        filed="2025-02-15",
                        derivation=Derivation(method="q4_from_fy_minus_9m",
                                              operands=(operand, operand)))
        self.assertEqual(first_public_date(derived), "2025-02-15")


class AnchorTests(unittest.TestCase):

    def test_restated_fact_is_priced_at_original_filing_not_selected_filing(self):
        facts = {"diluted_eps": [_fact(filed="2027-02-15", original_filed="2025-02-15")]}
        results, skipped = compute_pe_ratio(facts, _PRICES)
        self.assertEqual(skipped, [])
        self.assertEqual(_price_date(results[0]), "2025-02-17")
        self.assertAlmostEqual(results[0].value, 100.0 / 2.0)

    def test_missing_original_filing_uses_filed(self):
        facts = {"diluted_eps": [_fact(filed="2025-02-15")]}
        results, _ = compute_pe_ratio(facts, _PRICES)
        self.assertEqual(_price_date(results[0]), "2025-02-17")

    def test_period_end_price_is_never_used_even_when_it_exists(self):
        facts = {"diluted_eps": [_fact(filed="2025-02-15")]}
        results, _ = compute_pe_ratio(facts, _PRICES)
        self.assertNotEqual(_price_date(results[0]), "2024-12-31")

    def test_price_before_filing_is_not_accepted(self):
        # The only price predates the filing; the period end is not a
        # substitute anchor, so there is no price at all.
        facts = {"diluted_eps": [_fact(filed="2025-02-15")]}
        results, skipped = compute_pe_ratio(facts, [_price("2024-12-31"), _price("2025-02-14")])
        self.assertEqual(results, [])
        self.assertEqual(skipped[0].reason_code, "source_data_missing")

    def test_price_after_filing_is_accepted(self):
        vintage = select_price([_price("2025-02-21")], "2024-12-31", (_fact(filed="2025-02-15"),))
        self.assertEqual(vintage.price.date, "2025-02-21")
        self.assertFalse(vintage.stale)

    def test_anchor_is_the_latest_input_so_no_input_is_priced_before_it_was_public(self):
        early = _fact(end="2024-12-31", filed="2025-02-01")
        late = _fact(metric="capital_expenditures", end="2024-12-31", filed="2025-03-01")
        vintage = select_price([_price("2025-02-03"), _price("2025-03-03")], "2024-12-31", (early, late))
        self.assertEqual(vintage.anchor, "2025-03-01")
        self.assertEqual(vintage.price.date, "2025-03-03")


class StalenessTests(unittest.TestCase):

    def test_exactly_the_limit_is_accepted(self):
        self.assertEqual(PRICE_VINTAGE_MAX_DAYS, 180)
        # 2024-12-31 + 180 days = 2025-06-29
        facts = {"diluted_eps": [_fact(filed="2025-06-29")]}
        results, skipped = compute_pe_ratio(facts, [_price("2025-06-29")])
        self.assertEqual(skipped, [])
        self.assertEqual(len(results), 1)

    def test_one_day_beyond_the_limit_is_an_evidence_gap(self):
        facts = {"diluted_eps": [_fact(filed="2025-06-30")]}
        results, skipped = compute_pe_ratio(facts, [_price("2025-06-30")])
        self.assertEqual(results, [])
        self.assertEqual(len(skipped), 1)
        gap = skipped[0].to_evidence_gap()
        self.assertEqual(gap.reason_code, "invalid_metric_condition")
        self.assertEqual(gap.condition, STALE_PRICE_VINTAGE)
        self.assertEqual(gap.observed_value, 181.0)

    def test_long_first_filing_lag_is_a_gap_not_a_silent_fallback(self):
        # A period whose only structured occurrence is a comparative two
        # years later. Earlier prices exist, but none is after the figures
        # were public; the later one is not contemporaneous. No value.
        facts = {"diluted_eps": [_fact(fiscal_year=2007, start="2007-01-01", end="2007-12-31",
                                       filed="2010-02-25")]}
        prices = [_price("2008-02-29"), _price("2009-02-27"), _price("2010-02-26")]
        results, skipped = compute_pe_ratio(facts, prices)
        self.assertEqual(results, [])
        self.assertEqual(skipped[0].condition, STALE_PRICE_VINTAGE)

    def test_hole_in_price_series_after_timely_filing_is_a_gap(self):
        facts = {"diluted_eps": [_fact(filed="2025-02-15")]}
        results, skipped = compute_pe_ratio(facts, [_price("2025-09-01")])
        self.assertEqual(results, [])
        self.assertEqual(skipped[0].condition, STALE_PRICE_VINTAGE)

    def test_late_earlier_quarter_in_ttm_window_moves_the_anchor(self):
        quarters = [
            _fact(period_type="Q", fiscal_period="Q1", start="2024-01-01", end="2024-03-31",
                  value=0.5, filed="2024-05-01"),
            # Q2 first became public only in a filing a year later.
            _fact(period_type="Q", fiscal_period="Q2", start="2024-04-01", end="2024-06-30",
                  value=0.5, filed="2025-08-01"),
            _fact(period_type="Q", fiscal_period="Q3", start="2024-07-01", end="2024-09-30",
                  value=0.5, filed="2024-11-01"),
            _fact(period_type="Q", fiscal_period="Q4", start="2024-10-01", end="2024-12-31",
                  value=0.5, filed="2025-02-15"),
        ]
        prices = [_price("2025-02-17"), _price("2025-08-01")]
        results, skipped = compute_pe_ratio({"diluted_eps": quarters}, prices)
        # Pricing at 2025-02-17 would be look-ahead on Q2; the first price
        # after Q2 is 213 days past the window end.
        self.assertEqual(results, [])
        # Milestone 16.2: selected by period rather than by position. The
        # three quarters before the anchor now record their own reason for
        # having no twelve-month window behind them, so the anchor's
        # stale-price gap is no longer `skipped[0]`. Asserting on the period
        # under test says what this test means in any case.
        anchor = [s for s in skipped if s.end == "2024-12-31"]
        self.assertEqual(len(anchor), 1)
        self.assertEqual(anchor[0].condition, STALE_PRICE_VINTAGE)


class SameRuleAcrossMetricsTests(unittest.TestCase):

    def _pb_facts(self, **equity):
        fields = dict(metric="shareholders_equity", period_type="instant-FY", start=None,
                      value=1_000_000.0, filed="2025-02-15")
        fields.update(equity)
        return {
            "shareholders_equity": [_fact(**fields)],
            "diluted_shares_outstanding": [
                _fact(metric="diluted_shares_outstanding", value=100_000.0, filed="2025-02-15"),
            ],
        }

    def test_price_to_book_uses_original_filing(self):
        facts = self._pb_facts(filed="2027-02-15", original_filed="2025-02-15")
        results, skipped = compute_price_to_book(facts, _PRICES)
        self.assertEqual(skipped, [])
        self.assertEqual(_price_date(results[0]), "2025-02-17")

    def test_price_to_book_stale_is_a_gap(self):
        results, skipped = compute_price_to_book(self._pb_facts(filed="2027-02-15"), _PRICES)
        self.assertEqual(results, [])
        self.assertEqual(skipped[0].condition, STALE_PRICE_VINTAGE)

    def _fcf(self, cfo_filed, cfo_original=None, capex_filed="2025-02-15"):
        facts = {
            "cash_flow_from_operations": [
                _fact(metric="cash_flow_from_operations", value=800_000.0,
                      filed=cfo_filed, original_filed=cfo_original),
            ],
            "capital_expenditures": [
                _fact(metric="capital_expenditures", value=100_000.0, filed=capex_filed),
            ],
            "diluted_shares_outstanding": [
                _fact(metric="diluted_shares_outstanding", value=100_000.0, filed="2025-02-15"),
            ],
        }
        calculated = {"free_cash_flow": [CalculatedMetric(
            metric="free_cash_flow", label="FCF", period_type="FY", fiscal_year=2024,
            end="2024-12-31", value=700_000.0, unit="USD", inputs=())]}
        return compute_fcf_yield(facts, calculated, _PRICES)

    def test_fcf_yield_uses_original_filing(self):
        results, skipped = self._fcf(cfo_filed="2027-02-15", cfo_original="2025-02-15")
        self.assertEqual(skipped, [])
        self.assertEqual(_price_date(results[0]), "2025-02-17")

    def test_fcf_yield_capex_is_an_input_to_the_anchor(self):
        results, skipped = self._fcf(cfo_filed="2025-02-15", capex_filed="2027-02-15")
        self.assertEqual(results, [])
        self.assertEqual(skipped[0].condition, STALE_PRICE_VINTAGE)

    def test_fcf_yield_stale_is_a_gap(self):
        results, skipped = self._fcf(cfo_filed="2027-02-15")
        self.assertEqual(results, [])
        self.assertEqual(skipped[0].condition, STALE_PRICE_VINTAGE)


class NoUnintendedChangeTests(unittest.TestCase):
    """Timely, never-restated inputs must price exactly as before M15.12."""

    def test_timely_unrevised_inputs_match_legacy_filed_lookup(self):
        prices = [_price("2025-02-14", 90.0), _price("2025-02-21", 95.0), _price("2025-03-01", 99.0)]
        legacy = find_price_on_or_after(prices, "2025-02-15")

        pe, _ = compute_pe_ratio({"diluted_eps": [_fact()]}, prices)
        pb, _ = compute_price_to_book(SameRuleAcrossMetricsTests()._pb_facts(), prices)
        self.assertEqual(_price_date(pe[0]), legacy.date)
        self.assertEqual(_price_date(pb[0]), legacy.date)
        self.assertAlmostEqual(pe[0].value, 95.0 / 2.0)


class RestatedValueDisclosureTests(unittest.TestCase):
    """S6. The residual this module's docstring calls deliberately unsolved,
    made visible at the point of use.

    The price is correctly anchored to when the figures were FIRST public,
    so there is no look-ahead on the price. But the VALUE used is the one a
    later filing reported, and on the price's date that number did not
    exist. Nothing here changes the number; it records that the number and
    its price came from different states of the world.
    """

    def _pe(self, fact, prices=None, events=None):
        results, _skipped = compute_pe_ratio(
            {"diluted_eps": [fact]}, prices or _PRICES, events or []
        )
        return results

    def test_a_restated_value_paired_with_an_earlier_price_is_flagged(self):
        # Filed 2027, first public 2025: the 2025 price predates the
        # restatement, so the two describe different states of the world.
        results = self._pe(_fact(filed="2027-02-18", original_filed="2025-02-16"))
        self.assertEqual(len(results), 1)
        self.assertEqual(_price_date(results[0]), "2025-02-17")
        self.assertIn(FLAG, results[0].provenance_flags)

    def test_a_price_after_the_restating_filing_is_not_flagged(self):
        """The price and the value then share whatever state that filing
        described -- nothing is inconsistent, so nothing is disclosed."""
        results = self._pe(_fact(filed="2025-02-15", original_filed="2025-02-14"))
        self.assertEqual(len(results), 1)
        self.assertGreaterEqual(_price_date(results[0]), "2025-02-15")
        self.assertEqual(results[0].provenance_flags, ())

    def test_an_unrevised_value_is_not_flagged(self):
        results = self._pe(_fact())
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].provenance_flags, ())

    def test_a_precision_change_is_not_a_material_restatement(self):
        """A rounding change is not a different number, and flagging it
        would train a reader to ignore the flag."""
        results = self._pe(_fact(
            filed="2027-02-18", original_filed="2025-02-16",
            revision_type="precision_change",
        ))
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].provenance_flags, ())

    def test_a_fact_with_no_earlier_filing_is_not_flagged(self):
        """With no original_filed there is no "before the restatement" for
        a price to fall inside."""
        results = self._pe(_fact(
            filed="2025-02-15", original_filed=None,
            revision_type="material_restatement",
        ))
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].provenance_flags, ())

    def test_the_flag_never_changes_the_value_or_the_price(self):
        """A disclosure, not a correction: the arithmetic is byte-for-byte
        what it would have been without this milestone."""
        fact = _fact(filed="2027-02-18", original_filed="2025-02-16")
        results = self._pe(fact)
        self.assertEqual(len(results), 1)
        self.assertIn(FLAG, results[0].provenance_flags)
        self.assertAlmostEqual(results[0].value, 100.0 / fact.value)
        self.assertEqual(_price_date(results[0]), "2025-02-17")

    def test_only_a_known_flag_is_ever_emitted(self):
        results = self._pe(_fact(filed="2027-02-18", original_filed="2025-02-16"))
        for flag in results[0].provenance_flags:
            self.assertIn(flag, PROVENANCE_FLAGS)

    def test_price_to_book_discloses_a_restated_equity(self):
        """Equity is not a per-share input, so no basis conversion can
        explain its restatement away -- a different number is the finding."""
        facts = {
            "shareholders_equity": [_fact(
                metric="shareholders_equity", period_type="instant-FY", value=1000.0,
                filed="2027-02-18", original_filed="2025-02-16",
            )],
            "diluted_shares_outstanding": [_fact(
                metric="diluted_shares_outstanding", period_type="FY", value=100.0,
                filed="2025-02-15",
            )],
        }
        results, _skipped = compute_price_to_book(facts, _PRICES, [])
        self.assertEqual(len(results), 1)
        self.assertIn(FLAG, results[0].provenance_flags)

    def test_fcf_yield_discloses_a_restated_cash_flow(self):
        cfo = _fact(metric="cash_flow_from_operations", value=500.0,
                    filed="2027-02-18", original_filed="2025-02-16")
        facts = {
            "cash_flow_from_operations": [cfo],
            "capital_expenditures": [_fact(metric="capital_expenditures", value=100.0,
                                           filed="2025-02-15")],
            "diluted_shares_outstanding": [_fact(metric="diluted_shares_outstanding",
                                                 value=100.0, filed="2025-02-15")],
        }
        fcf = CalculatedMetric(
            metric="free_cash_flow", label="FCF", period_type="FY", fiscal_year=2024,
            end="2024-12-31", value=400.0, unit="USD", inputs=(),
        )
        results, _skipped = compute_fcf_yield(facts, {"free_cash_flow": [fcf]}, _PRICES, [])
        self.assertEqual(len(results), 1)
        self.assertIn(FLAG, results[0].provenance_flags)

    def test_an_unflagged_output_carries_an_empty_tuple_not_none(self):
        """Empty means "no flag was raised". It must be a real, iterable
        value so no consumer has to guard, and it must never be read as
        "verified clean"."""
        results = self._pe(_fact())
        self.assertEqual(results[0].provenance_flags, ())
        # What a consumer actually receives: asdict keeps the tuple, and
        # JSON renders it as an array, so the field is always present and
        # always iterable rather than sometimes absent.
        published = json.loads(json.dumps(results[0].to_dict()))
        self.assertEqual(published["provenance_flags"], [])


if __name__ == "__main__":
    unittest.main()
