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
    ContextSkipReason,
    _classify_direction,
    _crossed_zero,
    _trailing_metrics,
    generate_insights,
    rule_current_ratio_health,
    rule_fcf_health,
    rule_gross_margin_trend,
    rule_leverage_trend,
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


class CrossedZeroTests(unittest.TestCase):

    def test_carvana_shaped_sequence_crossed_zero(self):
        self.assertTrue(_crossed_zero([-0.20, 0.26, 0.48]))

    def test_consistently_positive_did_not_cross(self):
        self.assertFalse(_crossed_zero([0.10, 0.20, 0.35]))

    def test_consistently_negative_did_not_cross(self):
        self.assertFalse(_crossed_zero([-0.35, -0.20, -0.10]))

    def test_decline_into_negative_crossed_zero(self):
        self.assertTrue(_crossed_zero([0.35, 0.10, -0.10]))

    def test_zero_alone_does_not_count_as_crossing(self):
        # A value of exactly zero is neither negative nor positive --
        # touching zero without ever going to the other side isn't a
        # "crossing" in the sense this exists to capture.
        self.assertFalse(_crossed_zero([0.0, 0.0, 0.0]))
        self.assertFalse(_crossed_zero([0.0, 0.10, 0.20]))

    def test_single_value_cannot_cross(self):
        self.assertFalse(_crossed_zero([5.0]))

    def test_empty_cannot_cross(self):
        self.assertFalse(_crossed_zero([]))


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
        insight, skip = rule_revenue_growth_trend(calculated, "FY")

        self.assertIsNotNone(insight)
        self.assertIsNone(skip)
        self.assertEqual(insight.topic, "revenue_growth")
        self.assertEqual(insight.signal, "positive")
        self.assertIn("acelerando", insight.headline.lower())
        self.assertEqual(insight.fiscal_year, 2024)
        self.assertEqual(len(insight.evidence), 3)

    def test_consistently_positive_sequence_still_says_accelerating(self):
        # Explicit sanity check that Step 4 doesn't change the ordinary
        # case: a sequence that never crosses zero keeps the plain
        # "acelerando" headline, not the rebound wording.
        calculated = {
            "revenue_yoy_growth": [
                _calc("revenue_yoy_growth", "FY", 2022, "2022-12-31", 0.10),
                _calc("revenue_yoy_growth", "FY", 2023, "2023-12-31", 0.20),
                _calc("revenue_yoy_growth", "FY", 2024, "2024-12-31", 0.35),
            ]
        }
        insight, skip = rule_revenue_growth_trend(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.signal, "positive")
        self.assertIn("acelerando", insight.headline.lower())
        self.assertNotIn("recuperando", insight.headline.lower())

    def test_carvana_shaped_rebound_says_recovering_not_accelerating(self):
        # Carvana-like: contraction two periods back, then a recovery off
        # a shrunken base -- VALIDATION_REPORT.md's finding #3. Every delta
        # is still positive (so _classify_direction alone says
        # "increasing"), but the sequence crosses zero, so the headline
        # must distinguish this from clean acceleration. Signal stays
        # "positive" -- this is genuinely good news, just a different kind.
        calculated = {
            "revenue_yoy_growth": [
                _calc("revenue_yoy_growth", "FY", 2022, "2022-12-31", -0.20),
                _calc("revenue_yoy_growth", "FY", 2023, "2023-12-31", 0.26),
                _calc("revenue_yoy_growth", "FY", 2024, "2024-12-31", 0.48),
            ]
        }
        insight, skip = rule_revenue_growth_trend(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.signal, "positive")
        self.assertIn("recuperando", insight.headline.lower())
        self.assertNotIn("acelerando", insight.headline.lower())

    def test_decelerating_growth_is_warning(self):
        calculated = {
            "revenue_yoy_growth": [
                _calc("revenue_yoy_growth", "FY", 2022, "2022-12-31", 0.35),
                _calc("revenue_yoy_growth", "FY", 2023, "2023-12-31", 0.20),
                _calc("revenue_yoy_growth", "FY", 2024, "2024-12-31", 0.10),
            ]
        }
        insight, skip = rule_revenue_growth_trend(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.signal, "warning")
        self.assertIn("desacelerando", insight.headline.lower())

    def test_insufficient_history_produces_explicit_skip_reason_not_none(self):
        calculated = {
            "revenue_yoy_growth": [
                _calc("revenue_yoy_growth", "FY", 2023, "2023-12-31", 0.20),
                _calc("revenue_yoy_growth", "FY", 2024, "2024-12-31", 0.35),
            ]
        }
        insight, skip = rule_revenue_growth_trend(calculated, "FY")

        self.assertIsNone(insight)
        self.assertIsInstance(skip, ContextSkipReason)
        self.assertEqual(skip.topic, "revenue_growth")
        self.assertEqual(skip.period_type, "FY")
        self.assertIn("historial insuficiente", skip.reason)
        self.assertIn("se encontraron 2 de los 3", skip.reason)

    def test_missing_metric_produces_explicit_skip_reason_not_none(self):
        insight, skip = rule_revenue_growth_trend({}, "FY")

        self.assertIsNone(insight)
        self.assertIsInstance(skip, ContextSkipReason)
        self.assertEqual(skip.topic, "revenue_growth")
        self.assertIn("se encontraron 0 de los 3", skip.reason)


class GrossMarginTrendRuleTests(unittest.TestCase):

    def test_expanding_margin_is_positive(self):
        calculated = {
            "gross_margin": [
                _calc("gross_margin", "FY", 2022, "2022-12-31", 0.38),
                _calc("gross_margin", "FY", 2023, "2023-12-31", 0.40),
                _calc("gross_margin", "FY", 2024, "2024-12-31", 0.44),
            ]
        }
        insight, skip = rule_gross_margin_trend(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.topic, "margin_trend")
        self.assertEqual(insight.signal, "positive")
        self.assertIn("expandiendo", insight.headline.lower())

    def test_margin_recovering_from_negative_says_recovering_not_expanding(self):
        # A margin sequence crossing zero (e.g. a company selling briefly
        # below cost, then recovering) -- signal stays "positive", but the
        # headline should not read the same as ordinary expansion off an
        # already-healthy base.
        calculated = {
            "gross_margin": [
                _calc("gross_margin", "FY", 2022, "2022-12-31", -0.05),
                _calc("gross_margin", "FY", 2023, "2023-12-31", 0.10),
                _calc("gross_margin", "FY", 2024, "2024-12-31", 0.22),
            ]
        }
        insight, skip = rule_gross_margin_trend(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.signal, "positive")
        self.assertIn("recuperando", insight.headline.lower())
        self.assertNotIn("expandiendo", insight.headline.lower())

    def test_compressing_margin_is_warning(self):
        calculated = {
            "gross_margin": [
                _calc("gross_margin", "FY", 2022, "2022-12-31", 0.44),
                _calc("gross_margin", "FY", 2023, "2023-12-31", 0.40),
                _calc("gross_margin", "FY", 2024, "2024-12-31", 0.38),
            ]
        }
        insight, skip = rule_gross_margin_trend(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.signal, "warning")
        self.assertIn("comprimiendo", insight.headline.lower())

    def test_mixed_margin_trend(self):
        calculated = {
            "gross_margin": [
                _calc("gross_margin", "FY", 2022, "2022-12-31", 0.38),
                _calc("gross_margin", "FY", 2023, "2023-12-31", 0.44),
                _calc("gross_margin", "FY", 2024, "2024-12-31", 0.40),
            ]
        }
        insight, skip = rule_gross_margin_trend(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.signal, "neutral")
        self.assertIn("mixta", insight.headline.lower())

    def test_insufficient_history_produces_explicit_skip_reason_not_none(self):
        calculated = {
            "gross_margin": [
                _calc("gross_margin", "FY", 2024, "2024-12-31", 0.42),
            ]
        }
        insight, skip = rule_gross_margin_trend(calculated, "FY")

        self.assertIsNone(insight)
        self.assertIsInstance(skip, ContextSkipReason)
        self.assertEqual(skip.topic, "margin_trend")
        self.assertEqual(skip.period_type, "FY")
        self.assertIn("historial insuficiente", skip.reason)
        self.assertIn("se encontraron 1 de los 3", skip.reason)


class FcfHealthRuleTests(unittest.TestCase):

    def test_positive_and_growing(self):
        calculated = {
            "free_cash_flow": [
                _calc("free_cash_flow", "FY", 2022, "2022-12-31", 500.0),
                _calc("free_cash_flow", "FY", 2023, "2023-12-31", 700.0),
                _calc("free_cash_flow", "FY", 2024, "2024-12-31", 1000.0),
            ]
        }
        insight, skip = rule_fcf_health(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.topic, "cash_flow_health")
        self.assertEqual(insight.signal, "positive")
        self.assertIn("creciendo", insight.headline.lower())

    def test_fcf_crossing_zero_says_turned_positive_not_growing(self):
        # FCF sequence crossing zero -- signal stays "positive" (latest
        # value is healthy and the trend is upward), but the headline
        # should say it turned positive rather than implying it was
        # already healthy and simply grew further.
        calculated = {
            "free_cash_flow": [
                _calc("free_cash_flow", "FY", 2022, "2022-12-31", -100.0),
                _calc("free_cash_flow", "FY", 2023, "2023-12-31", 50.0),
                _calc("free_cash_flow", "FY", 2024, "2024-12-31", 300.0),
            ]
        }
        insight, skip = rule_fcf_health(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.signal, "positive")
        self.assertIn("pasó a ser positivo", insight.headline.lower())
        self.assertNotIn("creciendo", insight.headline.lower())

    def test_positive_but_shrinking_is_warning(self):
        calculated = {
            "free_cash_flow": [
                _calc("free_cash_flow", "FY", 2022, "2022-12-31", 1000.0),
                _calc("free_cash_flow", "FY", 2023, "2023-12-31", 700.0),
                _calc("free_cash_flow", "FY", 2024, "2024-12-31", 500.0),
            ]
        }
        insight, skip = rule_fcf_health(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.signal, "warning")
        self.assertIn("reduciendo", insight.headline.lower())

    def test_negative_and_worsening_is_negative_signal(self):
        calculated = {
            "free_cash_flow": [
                _calc("free_cash_flow", "FY", 2022, "2022-12-31", -100.0),
                _calc("free_cash_flow", "FY", 2023, "2023-12-31", -300.0),
                _calc("free_cash_flow", "FY", 2024, "2024-12-31", -600.0),
            ]
        }
        insight, skip = rule_fcf_health(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.signal, "negative")
        self.assertIn("empeorando", insight.headline.lower())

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
        insight, skip = rule_fcf_health(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.signal, "warning")
        self.assertIn("mejorando", insight.headline.lower())

    def test_exactly_zero_fcf_is_treated_as_healthy_boundary(self):
        calculated = {
            "free_cash_flow": [
                _calc("free_cash_flow", "FY", 2022, "2022-12-31", -200.0),
                _calc("free_cash_flow", "FY", 2023, "2023-12-31", -100.0),
                _calc("free_cash_flow", "FY", 2024, "2024-12-31", 0.0),
            ]
        }
        insight, skip = rule_fcf_health(calculated, "FY")

        # value >= 0 is the healthy bucket, so this should use the "True" side
        # of the lookup table (improving into breakeven), not the negative one.
        self.assertIsNone(skip)
        self.assertEqual(insight.signal, "positive")

    def test_insufficient_history_produces_explicit_skip_reason_not_none(self):
        calculated = {
            "free_cash_flow": [
                _calc("free_cash_flow", "FY", 2023, "2023-12-31", 700.0),
                _calc("free_cash_flow", "FY", 2024, "2024-12-31", 1000.0),
            ]
        }
        insight, skip = rule_fcf_health(calculated, "FY")

        self.assertIsNone(insight)
        self.assertIsInstance(skip, ContextSkipReason)
        self.assertEqual(skip.topic, "cash_flow_health")
        self.assertEqual(skip.period_type, "FY")
        self.assertIn("historial insuficiente", skip.reason)
        self.assertIn("se encontraron 2 de los 3", skip.reason)


class CurrentRatioHealthRuleTests(unittest.TestCase):
    """Milestone 07. Note the CalculatedMetric period_type is
    "instant-FY"/"instant-Q" (balance-sheet facts), while the rule is
    still called with plain "FY"/"Q" like every other rule -- exercises
    the _INSTANT_PERIOD_TYPE translation."""

    def test_healthy_and_improving(self):
        calculated = {
            "current_ratio": [
                _calc("current_ratio", "instant-FY", 2022, "2022-12-31", 1.5),
                _calc("current_ratio", "instant-FY", 2023, "2023-12-31", 1.8),
                _calc("current_ratio", "instant-FY", 2024, "2024-12-31", 2.2),
            ]
        }
        insight, skip = rule_current_ratio_health(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.topic, "current_ratio_health")
        self.assertEqual(insight.period_type, "FY")  # outer label, not "instant-FY"
        self.assertEqual(insight.signal, "positive")
        self.assertIn("saludable", insight.headline.lower())
        self.assertIn("mejorando", insight.headline.lower())

    def test_below_one_and_worsening_is_negative(self):
        calculated = {
            "current_ratio": [
                _calc("current_ratio", "instant-FY", 2022, "2022-12-31", 0.95),
                _calc("current_ratio", "instant-FY", 2023, "2023-12-31", 0.80),
                _calc("current_ratio", "instant-FY", 2024, "2024-12-31", 0.60),
            ]
        }
        insight, skip = rule_current_ratio_health(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.signal, "negative")
        self.assertIn("por debajo de 1,0", insight.headline)
        self.assertIn("empeorando", insight.headline.lower())

    def test_exactly_one_is_treated_as_healthy_boundary(self):
        calculated = {
            "current_ratio": [
                _calc("current_ratio", "instant-FY", 2022, "2022-12-31", 0.80),
                _calc("current_ratio", "instant-FY", 2023, "2023-12-31", 0.90),
                _calc("current_ratio", "instant-FY", 2024, "2024-12-31", 1.0),
            ]
        }
        insight, skip = rule_current_ratio_health(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.signal, "positive")
        self.assertIn("saludable", insight.headline.lower())

    def test_insufficient_history_produces_explicit_skip_reason_not_none(self):
        calculated = {
            "current_ratio": [
                _calc("current_ratio", "instant-FY", 2023, "2023-12-31", 1.5),
                _calc("current_ratio", "instant-FY", 2024, "2024-12-31", 1.8),
            ]
        }
        insight, skip = rule_current_ratio_health(calculated, "FY")

        self.assertIsNone(insight)
        self.assertIsInstance(skip, ContextSkipReason)
        self.assertEqual(skip.topic, "current_ratio_health")
        self.assertEqual(skip.period_type, "FY")  # outer label, not "instant-FY"
        self.assertIn("historial insuficiente", skip.reason)
        self.assertIn("se encontraron 2 de los 3", skip.reason)
        self.assertIn("períodos anuales", skip.reason)  # human-readable text uses the outer label too

    def test_quarterly_period_type_translates_to_instant_q(self):
        calculated = {
            "current_ratio": [
                _calc("current_ratio", "instant-Q", 2024, "2024-03-31", 1.5),
                _calc("current_ratio", "instant-Q", 2024, "2024-06-30", 1.6),
                _calc("current_ratio", "instant-Q", 2024, "2024-09-30", 1.7),
            ]
        }
        insight, skip = rule_current_ratio_health(calculated, "Q")

        self.assertIsNone(skip)
        self.assertIsNotNone(insight)
        self.assertEqual(insight.period_type, "Q")


class LeverageTrendRuleTests(unittest.TestCase):

    def test_declining_leverage_is_positive(self):
        calculated = {
            "leverage_ratio": [
                _calc("leverage_ratio", "instant-FY", 2022, "2022-12-31", 0.70),
                _calc("leverage_ratio", "instant-FY", 2023, "2023-12-31", 0.60),
                _calc("leverage_ratio", "instant-FY", 2024, "2024-12-31", 0.50),
            ]
        }
        insight, skip = rule_leverage_trend(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.topic, "leverage_trend")
        self.assertEqual(insight.signal, "positive")
        self.assertIn("disminuyendo", insight.headline.lower())

    def test_rising_leverage_is_warning_not_negative(self):
        # Rising leverage alone (still < 1.0, i.e. still solvent) is a
        # warning, not a hard negative -- how much leverage is too much is
        # industry-dependent, so this dimension doesn't assert a severity
        # beyond "worth watching" unless the distress threshold is crossed.
        calculated = {
            "leverage_ratio": [
                _calc("leverage_ratio", "instant-FY", 2022, "2022-12-31", 0.40),
                _calc("leverage_ratio", "instant-FY", 2023, "2023-12-31", 0.55),
                _calc("leverage_ratio", "instant-FY", 2024, "2024-12-31", 0.70),
            ]
        }
        insight, skip = rule_leverage_trend(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.signal, "warning")
        self.assertIn("aumentando", insight.headline.lower())

    def test_liabilities_exceeding_assets_is_distress_override(self):
        # The deferred Equity Ratio's logic, folded directly into leverage:
        # leverage > 1.0 means liabilities > assets, i.e. negative book
        # equity -- flagged as severe regardless of trend.
        calculated = {
            "leverage_ratio": [
                _calc("leverage_ratio", "instant-FY", 2022, "2022-12-31", 0.85),
                _calc("leverage_ratio", "instant-FY", 2023, "2023-12-31", 0.95),
                _calc("leverage_ratio", "instant-FY", 2024, "2024-12-31", 1.15),
            ]
        }
        insight, skip = rule_leverage_trend(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.signal, "negative")
        self.assertIn("los pasivos superan a los activos", insight.headline.lower())

    def test_distress_override_fires_even_when_trend_is_improving(self):
        # "Regardless of the trend" per the approved design: even though
        # leverage is DECREASING (improving) period over period, the
        # latest value is still > 1.0 -- still negative equity right now,
        # so the distress override must win, not the "disminuyendo" copy.
        calculated = {
            "leverage_ratio": [
                _calc("leverage_ratio", "instant-FY", 2022, "2022-12-31", 1.40),
                _calc("leverage_ratio", "instant-FY", 2023, "2023-12-31", 1.25),
                _calc("leverage_ratio", "instant-FY", 2024, "2024-12-31", 1.10),
            ]
        }
        insight, skip = rule_leverage_trend(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.signal, "negative")
        self.assertIn("los pasivos superan a los activos", insight.headline.lower())
        self.assertNotIn("disminuyendo", insight.headline.lower())

    def test_exactly_one_is_not_yet_distress(self):
        # latest == 1.0 exactly: liabilities == assets, equity == 0 --
        # not YET negative, so the override (latest > 1.0, strict) should
        # not fire; falls through to ordinary trend copy.
        calculated = {
            "leverage_ratio": [
                _calc("leverage_ratio", "instant-FY", 2022, "2022-12-31", 0.80),
                _calc("leverage_ratio", "instant-FY", 2023, "2023-12-31", 0.90),
                _calc("leverage_ratio", "instant-FY", 2024, "2024-12-31", 1.0),
            ]
        }
        insight, skip = rule_leverage_trend(calculated, "FY")

        self.assertIsNone(skip)
        self.assertNotEqual(insight.signal, "negative")
        self.assertIn("aumentando", insight.headline.lower())

    def test_insufficient_history_produces_explicit_skip_reason_not_none(self):
        calculated = {
            "leverage_ratio": [
                _calc("leverage_ratio", "instant-FY", 2023, "2023-12-31", 0.5),
                _calc("leverage_ratio", "instant-FY", 2024, "2024-12-31", 0.6),
            ]
        }
        insight, skip = rule_leverage_trend(calculated, "FY")

        self.assertIsNone(insight)
        self.assertIsInstance(skip, ContextSkipReason)
        self.assertEqual(skip.topic, "leverage_trend")
        self.assertEqual(skip.period_type, "FY")
        self.assertIn("se encontraron 2 de los 3", skip.reason)


class GenerateInsightsTests(unittest.TestCase):
    """generate_insights returns (insights, skipped) -- missing evidence
    must show up as an explicit ContextSkipReason, not just be absent from
    the insights list with no trace of why."""

    def test_full_data_produces_no_skips(self):
        calculated = {
            "revenue_yoy_growth": [
                _calc("revenue_yoy_growth", "FY", 2022, "2022-12-31", 0.10),
                _calc("revenue_yoy_growth", "FY", 2023, "2023-12-31", 0.20),
                _calc("revenue_yoy_growth", "FY", 2024, "2024-12-31", 0.35),
            ],
            "gross_margin": [
                _calc("gross_margin", "FY", 2022, "2022-12-31", 0.38),
                _calc("gross_margin", "FY", 2023, "2023-12-31", 0.40),
                _calc("gross_margin", "FY", 2024, "2024-12-31", 0.44),
            ],
            "free_cash_flow": [
                _calc("free_cash_flow", "FY", 2022, "2022-12-31", 500.0),
                _calc("free_cash_flow", "FY", 2023, "2023-12-31", 700.0),
                _calc("free_cash_flow", "FY", 2024, "2024-12-31", 1000.0),
            ],
            "current_ratio": [
                _calc("current_ratio", "instant-FY", 2022, "2022-12-31", 1.5),
                _calc("current_ratio", "instant-FY", 2023, "2023-12-31", 1.8),
                _calc("current_ratio", "instant-FY", 2024, "2024-12-31", 2.0),
            ],
            "leverage_ratio": [
                _calc("leverage_ratio", "instant-FY", 2022, "2022-12-31", 0.60),
                _calc("leverage_ratio", "instant-FY", 2023, "2023-12-31", 0.55),
                _calc("leverage_ratio", "instant-FY", 2024, "2024-12-31", 0.50),
            ],
        }
        insights, skipped = generate_insights(calculated)

        # 5 rules x FY only (no Q data at all) -- Q contributes 5 skips.
        self.assertEqual(len(insights), 5)
        self.assertEqual(len(skipped), 5)
        self.assertTrue(all(s.period_type == "Q" for s in skipped))

    def test_missing_metric_produces_skip_not_silent_omission(self):
        # revenue_yoy_growth entirely absent -- must not silently vanish
        # from the output with no trace.
        calculated = {
            "gross_margin": [
                _calc("gross_margin", "FY", 2022, "2022-12-31", 0.38),
                _calc("gross_margin", "FY", 2023, "2023-12-31", 0.40),
                _calc("gross_margin", "FY", 2024, "2024-12-31", 0.44),
            ],
        }
        insights, skipped = generate_insights(calculated)

        revenue_skips = [s for s in skipped if s.topic == "revenue_growth" and s.period_type == "FY"]
        self.assertEqual(len(revenue_skips), 1)
        self.assertIn("se encontraron 0 de los 3", revenue_skips[0].reason)
        self.assertTrue(all(i.topic != "revenue_growth" for i in insights))


if __name__ == "__main__":
    unittest.main()
