"""Tests for src/context.py: the trend classifier, trailing-window
extraction, and the three MVP rules.

Run with:
    python3 -m unittest discover -s tests
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.context import (
    _classify_direction,
    _trailing_metrics,
    rule_fcf_health,
    rule_gross_margin_trend,
    rule_revenue_growth_trend,
)
from src.models import CalculatedMetric


def _calc(metric, period_type, fiscal_year, end, value) -> CalculatedMetric:
    unit = "USD" if metric == "free_cash_flow" else "ratio"
    return CalculatedMetric(
        metric=metric,
        label=metric,
        period_type=period_type,
        fiscal_year=fiscal_year,
        end=end,
        value=value,
        unit=unit,
        inputs=(),
    )


class ClassifyDirectionTests(unittest.TestCase):
    """Thorough edge-case coverage of the shared math helper."""

    def test_strictly_increasing(self):
        self.assertEqual(_classify_direction([1, 2, 3]), "increasing")

    def test_strictly_decreasing(self):
        self.assertEqual(_classify_direction([3, 2, 1]), "decreasing")

    def test_all_flat(self):
        self.assertEqual(_classify_direction([5, 5, 5]), "flat")

    def test_plateau_then_up_is_increasing_not_mixed(self):
        self.assertEqual(_classify_direction([40, 40, 42]), "increasing")

    def test_down_then_plateau_is_decreasing_not_mixed(self):
        self.assertEqual(_classify_direction([42, 40, 40]), "decreasing")

    def test_reversal_up_then_down_is_mixed(self):
        self.assertEqual(_classify_direction([1, 3, 2]), "mixed")

    def test_reversal_down_then_up_is_mixed(self):
        self.assertEqual(_classify_direction([3, 1, 2]), "mixed")

    def test_negative_numbers_rising_toward_zero_is_increasing(self):
        self.assertEqual(_classify_direction([-5, -3, -1]), "increasing")

    def test_all_zero_is_flat(self):
        self.assertEqual(_classify_direction([0, 0, 0]), "flat")

    def test_two_values_up_is_increasing(self):
        self.assertEqual(_classify_direction([1, 2]), "increasing")

    def test_two_values_down_is_decreasing(self):
        self.assertEqual(_classify_direction([2, 1]), "decreasing")

    def test_two_values_equal_is_flat(self):
        self.assertEqual(_classify_direction([1, 1]), "flat")

    def test_single_value_is_insufficient_data(self):
        self.assertEqual(_classify_direction([1]), "insufficient_data")

    def test_empty_is_insufficient_data(self):
        self.assertEqual(_classify_direction([]), "insufficient_data")


class TrailingMetricsTests(unittest.TestCase):

    def test_returns_none_when_fewer_than_window(self):
        calculated = {
            "gross_margin": [
                _calc("gross_margin", "FY", 2023, "2023-12-31", 0.40),
                _calc("gross_margin", "FY", 2024, "2024-12-31", 0.42),
            ]
        }
        self.assertIsNone(_trailing_metrics(calculated, "gross_margin", "FY", window=3))

    def test_returns_last_n_sorted_oldest_to_newest(self):
        calculated = {
            "gross_margin": [
                _calc("gross_margin", "FY", 2024, "2024-12-31", 0.42),  # inserted out of order
                _calc("gross_margin", "FY", 2021, "2021-12-31", 0.35),  # too old, excluded
                _calc("gross_margin", "FY", 2022, "2022-12-31", 0.38),
                _calc("gross_margin", "FY", 2023, "2023-12-31", 0.40),
            ]
        }
        trailing = _trailing_metrics(calculated, "gross_margin", "FY", window=3)
        self.assertEqual([f.fiscal_year for f in trailing], [2022, 2023, 2024])

    def test_filters_by_period_type(self):
        calculated = {
            "gross_margin": [
                _calc("gross_margin", "Q", 2024, "2024-03-31", 0.30),
                _calc("gross_margin", "FY", 2022, "2022-12-31", 0.35),
                _calc("gross_margin", "FY", 2023, "2023-12-31", 0.38),
                _calc("gross_margin", "FY", 2024, "2024-12-31", 0.42),
            ]
        }
        trailing = _trailing_metrics(calculated, "gross_margin", "FY", window=3)
        self.assertEqual(len(trailing), 3)
        self.assertTrue(all(f.period_type == "FY" for f in trailing))


class RevenueGrowthTrendRuleTests(unittest.TestCase):

    def test_accelerating_growth_is_positive(self):
        calculated = {
            "revenue_yoy_growth": [
                _calc("revenue_yoy_growth", "FY", 2022, "2022-12-31", 0.10),
                _calc("revenue_yoy_growth", "FY", 2023, "2023-12-31", 0.20),
                _calc("revenue_yoy_growth", "FY", 2024, "2024-12-31", 0.35),
            ]
        }
        insight = rule_revenue_growth_trend(calculated, "FY")

        self.assertIsNotNone(insight)
        self.assertEqual(insight.topic, "revenue_growth")
        self.assertEqual(insight.signal, "positive")
        self.assertIn("accelerating", insight.headline.lower())
        self.assertEqual(insight.fiscal_year, 2024)
        self.assertEqual(len(insight.evidence), 3)

    def test_decelerating_growth_is_warning(self):
        calculated = {
            "revenue_yoy_growth": [
                _calc("revenue_yoy_growth", "FY", 2022, "2022-12-31", 0.35),
                _calc("revenue_yoy_growth", "FY", 2023, "2023-12-31", 0.20),
                _calc("revenue_yoy_growth", "FY", 2024, "2024-12-31", 0.10),
            ]
        }
        insight = rule_revenue_growth_trend(calculated, "FY")

        self.assertEqual(insight.signal, "warning")
        self.assertIn("decelerating", insight.headline.lower())

    def test_insufficient_history_returns_none_not_a_guess(self):
        calculated = {
            "revenue_yoy_growth": [
                _calc("revenue_yoy_growth", "FY", 2023, "2023-12-31", 0.20),
                _calc("revenue_yoy_growth", "FY", 2024, "2024-12-31", 0.35),
            ]
        }
        self.assertIsNone(rule_revenue_growth_trend(calculated, "FY"))

    def test_missing_metric_returns_none(self):
        self.assertIsNone(rule_revenue_growth_trend({}, "FY"))


class GrossMarginTrendRuleTests(unittest.TestCase):

    def test_expanding_margin_is_positive(self):
        calculated = {
            "gross_margin": [
                _calc("gross_margin", "FY", 2022, "2022-12-31", 0.38),
                _calc("gross_margin", "FY", 2023, "2023-12-31", 0.40),
                _calc("gross_margin", "FY", 2024, "2024-12-31", 0.44),
            ]
        }
        insight = rule_gross_margin_trend(calculated, "FY")

        self.assertEqual(insight.topic, "margin_trend")
        self.assertEqual(insight.signal, "positive")
        self.assertIn("expanding", insight.headline.lower())

    def test_compressing_margin_is_warning(self):
        calculated = {
            "gross_margin": [
                _calc("gross_margin", "FY", 2022, "2022-12-31", 0.44),
                _calc("gross_margin", "FY", 2023, "2023-12-31", 0.40),
                _calc("gross_margin", "FY", 2024, "2024-12-31", 0.38),
            ]
        }
        insight = rule_gross_margin_trend(calculated, "FY")

        self.assertEqual(insight.signal, "warning")
        self.assertIn("compressing", insight.headline.lower())

    def test_mixed_margin_trend(self):
        calculated = {
            "gross_margin": [
                _calc("gross_margin", "FY", 2022, "2022-12-31", 0.38),
                _calc("gross_margin", "FY", 2023, "2023-12-31", 0.44),
                _calc("gross_margin", "FY", 2024, "2024-12-31", 0.40),
            ]
        }
        insight = rule_gross_margin_trend(calculated, "FY")

        self.assertEqual(insight.signal, "neutral")
        self.assertIn("mixed", insight.headline.lower())


class FcfHealthRuleTests(unittest.TestCase):

    def test_positive_and_growing(self):
        calculated = {
            "free_cash_flow": [
                _calc("free_cash_flow", "FY", 2022, "2022-12-31", 500.0),
                _calc("free_cash_flow", "FY", 2023, "2023-12-31", 700.0),
                _calc("free_cash_flow", "FY", 2024, "2024-12-31", 1000.0),
            ]
        }
        insight = rule_fcf_health(calculated, "FY")

        self.assertEqual(insight.topic, "cash_flow_health")
        self.assertEqual(insight.signal, "positive")
        self.assertIn("growing", insight.headline.lower())

    def test_positive_but_shrinking_is_warning(self):
        calculated = {
            "free_cash_flow": [
                _calc("free_cash_flow", "FY", 2022, "2022-12-31", 1000.0),
                _calc("free_cash_flow", "FY", 2023, "2023-12-31", 700.0),
                _calc("free_cash_flow", "FY", 2024, "2024-12-31", 500.0),
            ]
        }
        insight = rule_fcf_health(calculated, "FY")

        self.assertEqual(insight.signal, "warning")
        self.assertIn("shrinking", insight.headline.lower())

    def test_negative_and_worsening_is_negative_signal(self):
        calculated = {
            "free_cash_flow": [
                _calc("free_cash_flow", "FY", 2022, "2022-12-31", -100.0),
                _calc("free_cash_flow", "FY", 2023, "2023-12-31", -300.0),
                _calc("free_cash_flow", "FY", 2024, "2024-12-31", -600.0),
            ]
        }
        insight = rule_fcf_health(calculated, "FY")

        self.assertEqual(insight.signal, "negative")
        self.assertIn("worsening", insight.headline.lower())

    def test_negative_but_improving_is_warning_not_positive(self):
        # Still burning cash overall -- shouldn't be labeled "positive"
        # just because the trajectory is improving.
        calculated = {
            "free_cash_flow": [
                _calc("free_cash_flow", "FY", 2022, "2022-12-31", -600.0),
                _calc("free_cash_flow", "FY", 2023, "2023-12-31", -300.0),
                _calc("free_cash_flow", "FY", 2024, "2024-12-31", -100.0),
            ]
        }
        insight = rule_fcf_health(calculated, "FY")

        self.assertEqual(insight.signal, "warning")
        self.assertIn("improving", insight.headline.lower())

    def test_exactly_zero_fcf_is_treated_as_healthy_boundary(self):
        calculated = {
            "free_cash_flow": [
                _calc("free_cash_flow", "FY", 2022, "2022-12-31", -200.0),
                _calc("free_cash_flow", "FY", 2023, "2023-12-31", -100.0),
                _calc("free_cash_flow", "FY", 2024, "2024-12-31", 0.0),
            ]
        }
        insight = rule_fcf_health(calculated, "FY")

        # value >= 0 is the healthy bucket, so this should use the "True" side
        # of the lookup table (improving into breakeven), not the negative one.
        self.assertEqual(insight.signal, "positive")


if __name__ == "__main__":
    unittest.main()
