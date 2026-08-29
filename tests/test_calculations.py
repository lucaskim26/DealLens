"""Tests for src/calculations.py: exact period matching, YoY guards, and
defensive FCF sign handling.

Run with:
    python3 -m unittest discover -s tests
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.calculations import (
    calculate_all,
    compute_all_balance_sheet_ratios,
    compute_free_cash_flow,
    compute_margin,
    compute_yoy_growth,
    detect_all_ytd_only_periods,
    detect_ytd_only_periods,
)
from src.models import NormalizedFact


def _fact(
    metric="revenue",
    period_type="FY",
    fiscal_year=2024,
    fiscal_period="FY",
    start="2024-01-01",
    end="2024-12-31",
    value=1000.0,
    revision_type="none",
    **overrides,
) -> NormalizedFact:
    defaults = dict(
        metric=metric,
        label=metric,
        statement="income_statement",
        concept="TestConcept",
        unit="USD",
        period_type=period_type,
        fiscal_year=fiscal_year,
        fiscal_period=fiscal_period,
        start=start,
        end=end,
        value=value,
        form="10-K",
        filed="2024-02-01",
        accession_number="A",
        filing_fiscal_year=fiscal_year,
        filing_fiscal_period="FY",
        revision_type=revision_type,
        original_value=None,
        original_form=None,
        original_filed=None,
        original_accession_number=None,
    )
    defaults.update(overrides)
    return NormalizedFact(**defaults)


class ComputeMarginTests(unittest.TestCase):

    def test_exact_period_match_computes_margin(self):
        facts_by_metric = {
            "gross_profit": [_fact(metric="gross_profit", value=400.0)],
            "revenue": [_fact(metric="revenue", value=1000.0)],
        }
        results, skipped = compute_margin(facts_by_metric, "gross_profit", "revenue", "gross_margin", "Gross Margin")

        self.assertEqual(len(results), 1)
        self.assertEqual(skipped, [])
        self.assertAlmostEqual(results[0].value, 0.4)
        self.assertEqual(results[0].unit, "ratio")
        self.assertEqual({i.metric for i in results[0].inputs}, {"gross_profit", "revenue"})

    def test_mismatched_period_type_does_not_match(self):
        # Same end date, but one is FY and the other is a discrete Q --
        # must not be paired even though end dates coincide.
        facts_by_metric = {
            "gross_profit": [_fact(metric="gross_profit", period_type="Q",
                                    start="2024-10-01", end="2024-12-31", value=100.0)],
            "revenue": [_fact(metric="revenue", period_type="FY",
                               start="2024-01-01", end="2024-12-31", value=1000.0)],
        }
        results, skipped = compute_margin(facts_by_metric, "gross_profit", "revenue", "gross_margin", "Gross Margin")

        self.assertEqual(results, [])
        self.assertEqual(len(skipped), 1)
        self.assertIn("no matching revenue", skipped[0].reason)

    def test_missing_denominator_period_is_skipped_not_estimated(self):
        facts_by_metric = {
            "gross_profit": [_fact(metric="gross_profit", fiscal_year=2016,
                                    start="2016-01-01", end="2016-12-31", value=100.0)],
            "revenue": [],
        }
        results, skipped = compute_margin(facts_by_metric, "gross_profit", "revenue", "gross_margin", "Gross Margin")

        self.assertEqual(results, [])
        self.assertEqual(len(skipped), 1)
        self.assertEqual(skipped[0].period_label, "FY2016")

    def test_zero_denominator_is_skipped(self):
        facts_by_metric = {
            "gross_profit": [_fact(metric="gross_profit", value=100.0)],
            "revenue": [_fact(metric="revenue", value=0.0)],
        }
        results, skipped = compute_margin(facts_by_metric, "gross_profit", "revenue", "gross_margin", "Gross Margin")

        self.assertEqual(results, [])
        self.assertEqual(len(skipped), 1)
        self.assertIn("zero", skipped[0].reason)


class ComputeYoyGrowthTests(unittest.TestCase):

    def test_fy_matches_fy_one_year_apart(self):
        facts_by_metric = {
            "revenue": [
                _fact(fiscal_year=2023, start="2023-01-01", end="2023-12-31", value=1000.0),
                _fact(fiscal_year=2024, start="2024-01-01", end="2024-12-31", value=1200.0),
            ]
        }
        results, skipped = compute_yoy_growth(facts_by_metric, "revenue", "Revenue")

        self.assertEqual(len(results), 1)  # 2023 has no prior year -> only 2024 computed
        self.assertAlmostEqual(results[0].value, 0.2)
        self.assertEqual(results[0].fiscal_year, 2024)

    def test_quarter_matches_same_quarter_not_adjacent_quarter(self):
        facts_by_metric = {
            "revenue": [
                _fact(period_type="Q", fiscal_period="Q1", fiscal_year=2023,
                      start="2023-01-01", end="2023-03-31", value=100.0),  # Q1 2023
                _fact(period_type="Q", fiscal_period="Q2", fiscal_year=2023,
                      start="2023-04-01", end="2023-06-30", value=110.0),  # Q2 2023
                _fact(period_type="Q", fiscal_period="Q1", fiscal_year=2024,
                      start="2024-01-01", end="2024-03-31", value=150.0),  # Q1 2024
            ]
        }
        results, skipped = compute_yoy_growth(facts_by_metric, "revenue", "Revenue")

        # Q1 2024 must match Q1 2023 (100.0), not Q2 2023 (110.0) -- by
        # fiscal_period label, not by (month, day) of end.
        q1_2024_result = [r for r in results if r.end == "2024-03-31"]
        self.assertEqual(len(q1_2024_result), 1)
        self.assertAlmostEqual(q1_2024_result[0].value, 0.5)  # (150-100)/100

    def test_no_prior_year_is_skipped_not_estimated(self):
        facts_by_metric = {
            "revenue": [_fact(fiscal_year=2009, start="2009-01-01", end="2009-12-31", value=500.0)],
        }
        results, skipped = compute_yoy_growth(facts_by_metric, "revenue", "Revenue")

        self.assertEqual(results, [])
        self.assertEqual(len(skipped), 1)
        self.assertIn("no comparable", skipped[0].reason)

    def test_zero_prior_value_is_skipped(self):
        # 2023 itself is also skipped (no 2022 comparable) -- that's
        # expected; what matters here is why 2024 was skipped.
        facts_by_metric = {
            "revenue": [
                _fact(fiscal_year=2023, start="2023-01-01", end="2023-12-31", value=0.0),
                _fact(fiscal_year=2024, start="2024-01-01", end="2024-12-31", value=1200.0),
            ]
        }
        results, skipped = compute_yoy_growth(facts_by_metric, "revenue", "Revenue")

        self.assertEqual(results, [])
        skip_2024 = next(s for s in skipped if s.period_label == "FY2024")
        self.assertIn("zero", skip_2024.reason)

    def test_negative_prior_value_is_skipped(self):
        facts_by_metric = {
            "revenue": [
                _fact(fiscal_year=2023, start="2023-01-01", end="2023-12-31", value=-50.0),
                _fact(fiscal_year=2024, start="2024-01-01", end="2024-12-31", value=1200.0),
            ]
        }
        results, skipped = compute_yoy_growth(facts_by_metric, "revenue", "Revenue")

        self.assertEqual(results, [])
        skip_2024 = next(s for s in skipped if s.period_label == "FY2024")
        self.assertIn("negative", skip_2024.reason)

    def test_shifting_fiscal_dates_still_match_via_fiscal_period(self):
        # Apple-shaped: fiscal quarter-end dates shift by a few days every
        # year (52/53-week fiscal calendar) -- the (month, day) of `end`
        # differs between the two facts below, but fiscal_period-based
        # matching must still succeed. Validated against real Apple data:
        # the old (month, day) matching produced 0 of 86 possible YoY
        # periods across Apple's entire 19-year history.
        facts_by_metric = {
            "revenue": [
                _fact(period_type="Q", fiscal_period="Q1", fiscal_year=2024,
                      start="2023-09-25", end="2023-12-30", value=1000.0),
                _fact(period_type="Q", fiscal_period="Q1", fiscal_year=2025,
                      start="2024-09-29", end="2024-12-28", value=1200.0),
            ]
        }
        results, skipped = compute_yoy_growth(facts_by_metric, "revenue", "Revenue")

        self.assertEqual(len(results), 1)
        self.assertAlmostEqual(results[0].value, 0.2)
        self.assertEqual(results[0].fiscal_year, 2025)

    def test_missing_fiscal_period_is_skipped_not_guessed(self):
        # normalize.py sets fiscal_period=None when no occurrence could be
        # trusted (see rule 5) -- such a fact must be excluded from YoY
        # matching outright, with a stated reason, never matched on a guess.
        facts_by_metric = {
            "revenue": [
                _fact(fiscal_year=2023, fiscal_period="FY", start="2023-01-01", end="2023-12-31", value=1000.0),
                _fact(fiscal_year=2024, fiscal_period=None, start="2024-01-01", end="2024-12-31", value=1200.0),
            ]
        }
        results, skipped = compute_yoy_growth(facts_by_metric, "revenue", "Revenue")

        self.assertEqual(results, [])
        skip_2024 = next(s for s in skipped if s.period_label == "FY2024")
        self.assertIn("fiscal period label unavailable", skip_2024.reason)


class ComputeFreeCashFlowTests(unittest.TestCase):

    def test_normal_positive_capex_is_subtracted(self):
        facts_by_metric = {
            "cash_flow_from_operations": [_fact(metric="cash_flow_from_operations", value=1000.0)],
            "capital_expenditures": [_fact(metric="capital_expenditures", value=300.0)],
        }
        results, skipped, warnings = compute_free_cash_flow(facts_by_metric)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].value, 700.0)
        self.assertEqual(results[0].unit, "USD")
        self.assertEqual(warnings, [])

    def test_negative_capex_is_still_subtracted_as_magnitude_not_added(self):
        # Defensive case: if CapEx were ever reported as negative, FCF must
        # still be CFO - |capex|, not CFO - (-capex) = CFO + capex, which
        # would incorrectly inflate free cash flow.
        facts_by_metric = {
            "cash_flow_from_operations": [_fact(metric="cash_flow_from_operations", value=1000.0)],
            "capital_expenditures": [_fact(metric="capital_expenditures", value=-300.0)],
        }
        results, skipped, warnings = compute_free_cash_flow(facts_by_metric)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].value, 700.0)  # NOT 1300.0
        self.assertEqual(len(warnings), 1)
        self.assertIn("negative", warnings[0])

    def test_missing_capex_period_is_skipped_not_estimated(self):
        facts_by_metric = {
            "cash_flow_from_operations": [_fact(metric="cash_flow_from_operations",
                                                 fiscal_year=2016, start="2016-01-01",
                                                 end="2016-12-31", value=1000.0)],
            "capital_expenditures": [],
        }
        results, skipped, warnings = compute_free_cash_flow(facts_by_metric)

        self.assertEqual(results, [])
        self.assertEqual(len(skipped), 1)
        self.assertEqual(skipped[0].period_label, "FY2016")


class ComputeAllBalanceSheetRatiosTests(unittest.TestCase):
    """Milestone 07: Current Ratio and Leverage Ratio, computed by reusing
    compute_margin directly against instant (balance-sheet) facts."""

    def test_current_ratio_and_leverage_ratio_computed_from_instant_facts(self):
        facts_by_metric = {
            "current_assets": [_fact(metric="current_assets", period_type="instant-FY",
                                      start=None, end="2024-12-31", value=500.0)],
            "current_liabilities": [_fact(metric="current_liabilities", period_type="instant-FY",
                                           start=None, end="2024-12-31", value=250.0)],
            "total_liabilities": [_fact(metric="total_liabilities", period_type="instant-FY",
                                         start=None, end="2024-12-31", value=600.0)],
            "total_assets": [_fact(metric="total_assets", period_type="instant-FY",
                                    start=None, end="2024-12-31", value=1000.0)],
        }
        results, skipped = compute_all_balance_sheet_ratios(facts_by_metric)

        by_metric = {r.metric: r for r in results}
        self.assertEqual(skipped, [])
        self.assertAlmostEqual(by_metric["current_ratio"].value, 2.0)  # 500 / 250
        self.assertEqual(by_metric["current_ratio"].label, "Liquidez corriente")
        self.assertAlmostEqual(by_metric["leverage_ratio"].value, 0.6)  # 600 / 1000
        self.assertEqual(by_metric["leverage_ratio"].label, "Ratio de endeudamiento")

    def test_zero_current_liabilities_is_skipped_not_divided(self):
        facts_by_metric = {
            "current_assets": [_fact(metric="current_assets", period_type="instant-FY",
                                      start=None, end="2024-12-31", value=500.0)],
            "current_liabilities": [_fact(metric="current_liabilities", period_type="instant-FY",
                                           start=None, end="2024-12-31", value=0.0)],
        }
        results, skipped = compute_all_balance_sheet_ratios(facts_by_metric)

        self.assertEqual([r for r in results if r.metric == "current_ratio"], [])
        current_ratio_skips = [s for s in skipped if s.metric == "current_ratio"]
        self.assertEqual(len(current_ratio_skips), 1)
        self.assertIn("zero", current_ratio_skips[0].reason)

    def test_missing_total_assets_period_is_skipped_not_estimated(self):
        facts_by_metric = {
            "total_liabilities": [_fact(metric="total_liabilities", period_type="instant-FY",
                                         start=None, fiscal_year=2016, end="2016-12-31", value=600.0)],
            "total_assets": [],
        }
        results, skipped = compute_all_balance_sheet_ratios(facts_by_metric)

        self.assertEqual([r for r in results if r.metric == "leverage_ratio"], [])
        leverage_skips = [s for s in skipped if s.metric == "leverage_ratio"]
        self.assertEqual(len(leverage_skips), 1)
        self.assertEqual(leverage_skips[0].period_label, "FY2016")


class DetectYtdOnlyPeriodsTests(unittest.TestCase):
    """Milestone 12.2: detect_ytd_only_periods -- the intentional_not_derived
    detection deferred from 12.1."""

    def test_ytd_h1_without_matching_q2_is_reported(self):
        facts_by_metric = {
            "cash_flow_from_operations": [
                _fact(metric="cash_flow_from_operations", period_type="YTD-H1",
                      fiscal_period="Q2", fiscal_year=2025, start="2025-01-01", end="2025-06-30", value=261_000_000),
            ],
        }
        gaps = detect_ytd_only_periods(facts_by_metric, "cash_flow_from_operations")
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0].reason_code, "intentional_not_derived")
        self.assertEqual(gaps[0].period_type, "Q")
        self.assertEqual(gaps[0].period_label, "Q 2025-06-30")
        self.assertIsNotNone(gaps[0].available_alternative)
        self.assertIn("261,000,000", gaps[0].available_alternative)

    def test_ytd_9m_without_matching_q3_is_reported(self):
        facts_by_metric = {
            "cash_flow_from_operations": [
                _fact(metric="cash_flow_from_operations", period_type="YTD-9M",
                      fiscal_period="Q3", fiscal_year=2025, start="2025-01-01", end="2025-09-30", value=606_000_000),
            ],
        }
        gaps = detect_ytd_only_periods(facts_by_metric, "cash_flow_from_operations")
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0].period_label, "Q 2025-09-30")

    def test_no_gap_when_discrete_quarter_already_exists(self):
        # Most filers tag both -- nothing to report when the discrete Q2
        # fact is genuinely present alongside the YTD-H1 one.
        facts_by_metric = {
            "cash_flow_from_operations": [
                _fact(metric="cash_flow_from_operations", period_type="YTD-H1",
                      fiscal_period="Q2", fiscal_year=2025, start="2025-01-01", end="2025-06-30", value=261_000_000),
                _fact(metric="cash_flow_from_operations", period_type="Q",
                      fiscal_period="Q2", fiscal_year=2025, start="2025-04-01", end="2025-06-30", value=140_000_000),
            ],
        }
        gaps = detect_ytd_only_periods(facts_by_metric, "cash_flow_from_operations")
        self.assertEqual(gaps, [])

    def test_untrustworthy_fiscal_period_is_not_matched_on_a_guess(self):
        # fiscal_period=None on the YTD fact itself -- must not report a
        # gap it can't reliably label, same as YoY matching's own rule.
        facts_by_metric = {
            "cash_flow_from_operations": [
                _fact(metric="cash_flow_from_operations", period_type="YTD-H1",
                      fiscal_period=None, fiscal_year=2016, start="2016-01-01", end="2016-06-30", value=-100_592_000),
            ],
        }
        gaps = detect_ytd_only_periods(facts_by_metric, "cash_flow_from_operations")
        self.assertEqual(gaps, [])

    def test_fy_facts_are_ignored(self):
        facts_by_metric = {
            "cash_flow_from_operations": [
                _fact(metric="cash_flow_from_operations", period_type="FY",
                      fiscal_period="FY", fiscal_year=2025, start="2025-01-01", end="2025-12-31", value=900_000_000),
            ],
        }
        gaps = detect_ytd_only_periods(facts_by_metric, "cash_flow_from_operations")
        self.assertEqual(gaps, [])

    def test_detect_all_runs_generically_across_every_metric_key(self):
        facts_by_metric = {
            "cash_flow_from_operations": [
                _fact(metric="cash_flow_from_operations", period_type="YTD-H1",
                      fiscal_period="Q2", fiscal_year=2025, start="2025-01-01", end="2025-06-30", value=261_000_000),
            ],
            "capital_expenditures": [
                _fact(metric="capital_expenditures", period_type="YTD-9M",
                      fiscal_period="Q3", fiscal_year=2025, start="2025-01-01", end="2025-09-30", value=90_000_000),
            ],
            "revenue": [
                _fact(metric="revenue", period_type="FY", fiscal_period="FY", end="2025-12-31", value=1000.0),
            ],
        }
        gaps = detect_all_ytd_only_periods(facts_by_metric)
        gap_metrics = {g.metric for g in gaps}
        self.assertEqual(gap_metrics, {"cash_flow_from_operations", "capital_expenditures"})

    def test_calculate_all_surfaces_intentional_not_derived_gaps(self):
        facts_by_metric = {
            "cash_flow_from_operations": [
                _fact(metric="cash_flow_from_operations", period_type="YTD-H1",
                      fiscal_period="Q2", fiscal_year=2025, start="2025-01-01", end="2025-06-30", value=261_000_000),
            ],
        }
        _results, skipped, _warnings = calculate_all(facts_by_metric)
        intentional = [s for s in skipped if s.reason_code == "intentional_not_derived"]
        self.assertEqual(len(intentional), 1)
        self.assertEqual(intentional[0].metric, "cash_flow_from_operations")


if __name__ == "__main__":
    unittest.main()
