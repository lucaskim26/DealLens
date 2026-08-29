"""Tests for src/cross_context.py: Cross-Metric Context, Milestone 13.

Three things matter most:
1. Each rule fires on its exact documented trigger and not on adjacent
   near-misses.
2. Coverage gating: a rule never fires when either side lacks a real
   signal (simulating an EvidenceGap by simply omitting that topic).
3. Exact-`end`-date matching: two Insights for the same period_type but
   different `end` dates must never be combined -- this is the critical
   edge case found during design (cash_flow_health can legitimately lag
   other Fundamentals topics within the same period_type).

Run with:
    python3 -m unittest discover -s tests
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.cross_context import generate_cross_metric_insights
from src.models import Insight, ValuationInsight

_TOPIC_METRIC = {
    "revenue_growth": "revenue_yoy_growth",
    "margin_trend": "gross_margin",
    "cash_flow_health": "free_cash_flow",
    "current_ratio_health": "current_ratio",
    "leverage_trend": "leverage_ratio",
}

_VAL_TOPIC_METRIC = {
    "pe_valuation": "pe_ratio",
    "pb_valuation": "price_to_book",
    "fcf_yield_valuation": "fcf_yield",
}


def _insight(topic, signal, period_type="FY", fiscal_year=2025, end="2025-12-31") -> Insight:
    return Insight(
        topic=topic, metric=_TOPIC_METRIC[topic], period_type=period_type,
        fiscal_year=fiscal_year, end=end, signal=signal,
        headline=f"{topic} headline", detail="", evidence=(),
    )


def _val_insight(topic, level, period_type="FY", fiscal_year=2025, end="2025-12-31") -> ValuationInsight:
    return ValuationInsight(
        topic=topic, metric=_VAL_TOPIC_METRIC[topic], period_type=period_type,
        fiscal_year=fiscal_year, end=end, level=level,
        headline=f"{topic} headline", detail="", evidence=(),
    )


def _by_relationship(results, period_type, relationship):
    return [r for r in results[period_type] if r.relationship == relationship]


class ProfitabilityVsLiquidityTests(unittest.TestCase):

    def test_fires_on_positive_margin_and_unfavorable_current_ratio(self):
        insights = [
            _insight("margin_trend", "positive", end="2025-12-31"),
            _insight("current_ratio_health", "negative", end="2025-12-31"),
        ]
        results = generate_cross_metric_insights(insights, [])
        matches = _by_relationship(results, "FY", "profitability_vs_liquidity")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].kind, "divergence")
        self.assertEqual(matches[0].headline, "La rentabilidad está mejorando mientras la liquidez de corto plazo se debilita.")

    def test_does_not_fire_when_current_ratio_neutral(self):
        insights = [
            _insight("margin_trend", "positive", end="2025-12-31"),
            _insight("current_ratio_health", "neutral", end="2025-12-31"),
        ]
        results = generate_cross_metric_insights(insights, [])
        self.assertEqual(_by_relationship(results, "FY", "profitability_vs_liquidity"), [])

    def test_does_not_fire_when_margin_not_positive(self):
        insights = [
            _insight("margin_trend", "warning", end="2025-12-31"),
            _insight("current_ratio_health", "negative", end="2025-12-31"),
        ]
        results = generate_cross_metric_insights(insights, [])
        self.assertEqual(_by_relationship(results, "FY", "profitability_vs_liquidity"), [])

    def test_does_not_fire_when_current_ratio_missing(self):
        # Simulates an EvidenceGap: current_ratio_health simply absent.
        insights = [_insight("margin_trend", "positive", end="2025-12-31")]
        results = generate_cross_metric_insights(insights, [])
        self.assertEqual(_by_relationship(results, "FY", "profitability_vs_liquidity"), [])


class LeverageVsValuationTests(unittest.TestCase):

    def test_fires_on_unfavorable_leverage_and_cheap_pb(self):
        insights = [_insight("leverage_trend", "warning", end="2025-12-31")]
        valuation_insights = [_val_insight("pb_valuation", "low", end="2025-12-31")]
        results = generate_cross_metric_insights(insights, valuation_insights)
        matches = _by_relationship(results, "FY", "leverage_vs_valuation")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].kind, "mechanical")
        self.assertIn("cambio en la estructura del balance", matches[0].headline)

    def test_does_not_fire_when_pb_fair(self):
        insights = [_insight("leverage_trend", "warning", end="2025-12-31")]
        valuation_insights = [_val_insight("pb_valuation", "fair", end="2025-12-31")]
        results = generate_cross_metric_insights(insights, valuation_insights)
        self.assertEqual(_by_relationship(results, "FY", "leverage_vs_valuation"), [])

    def test_does_not_fire_when_pb_high_ie_rich(self):
        # high P/B level -> "rich" direction, not "cheap" -- must not fire.
        insights = [_insight("leverage_trend", "warning", end="2025-12-31")]
        valuation_insights = [_val_insight("pb_valuation", "high", end="2025-12-31")]
        results = generate_cross_metric_insights(insights, valuation_insights)
        self.assertEqual(_by_relationship(results, "FY", "leverage_vs_valuation"), [])

    def test_does_not_fire_when_leverage_favorable(self):
        insights = [_insight("leverage_trend", "positive", end="2025-12-31")]
        valuation_insights = [_val_insight("pb_valuation", "low", end="2025-12-31")]
        results = generate_cross_metric_insights(insights, valuation_insights)
        self.assertEqual(_by_relationship(results, "FY", "leverage_vs_valuation"), [])

    def test_does_not_fire_when_valuation_entirely_unavailable(self):
        # Simulates CVNA Q: leverage present, zero ValuationInsights at all.
        insights = [_insight("leverage_trend", "warning", end="2025-12-31")]
        results = generate_cross_metric_insights(insights, [])
        self.assertEqual(_by_relationship(results, "FY", "leverage_vs_valuation"), [])

    def test_does_not_fire_when_leverage_missing_entirely(self):
        # Simulates KO: no leverage_trend Insight at all, in any period.
        valuation_insights = [_val_insight("pb_valuation", "low", end="2025-12-31")]
        results = generate_cross_metric_insights([], valuation_insights)
        self.assertEqual(_by_relationship(results, "FY", "leverage_vs_valuation"), [])


class GrowthVsProfitabilityTests(unittest.TestCase):

    def test_divergence_fires_on_positive_growth_and_warning_margin(self):
        insights = [
            _insight("revenue_growth", "positive", end="2025-12-31"),
            _insight("margin_trend", "warning", end="2025-12-31"),
        ]
        results = generate_cross_metric_insights(insights, [])
        matches = _by_relationship(results, "FY", "growth_vs_profitability")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].kind, "divergence")
        self.assertEqual(matches[0].headline, "Los ingresos crecen mientras el margen bruto se comprime.")

    def test_reinforcement_fires_on_both_positive(self):
        insights = [
            _insight("revenue_growth", "positive", end="2025-12-31"),
            _insight("margin_trend", "positive", end="2025-12-31"),
        ]
        results = generate_cross_metric_insights(insights, [])
        matches = _by_relationship(results, "FY", "growth_vs_profitability")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].kind, "reinforcement")
        self.assertEqual(matches[0].headline, "El crecimiento viene acompañado de una rentabilidad en mejora.")

    def test_does_not_fire_when_margin_neutral(self):
        insights = [
            _insight("revenue_growth", "positive", end="2025-12-31"),
            _insight("margin_trend", "neutral", end="2025-12-31"),
        ]
        results = generate_cross_metric_insights(insights, [])
        self.assertEqual(_by_relationship(results, "FY", "growth_vs_profitability"), [])

    def test_does_not_fire_when_growth_not_positive(self):
        insights = [
            _insight("revenue_growth", "neutral", end="2025-12-31"),
            _insight("margin_trend", "positive", end="2025-12-31"),
        ]
        results = generate_cross_metric_insights(insights, [])
        self.assertEqual(_by_relationship(results, "FY", "growth_vs_profitability"), [])


class LeverageVsCashGenerationTests(unittest.TestCase):
    """No live case exists today -- validated entirely via synthetic
    fixtures, same standard Milestone 12 applied to "strong + rich"."""

    def test_fires_on_both_unfavorable(self):
        insights = [
            _insight("leverage_trend", "warning", end="2025-12-31"),
            _insight("cash_flow_health", "negative", end="2025-12-31"),
        ]
        results = generate_cross_metric_insights(insights, [])
        matches = _by_relationship(results, "FY", "leverage_vs_cash_generation")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].kind, "divergence")
        self.assertEqual(
            matches[0].headline,
            "El endeudamiento y la generación de caja se mueven ambos en dirección desfavorable en este período.",
        )
        # Must never use dramatic/predictive language.
        for banned in ("distress", "risk", "danger", "warning sign"):
            self.assertNotIn(banned, matches[0].headline.lower())

    def test_does_not_fire_when_cash_flow_favorable(self):
        # The actual live shape of MELI's data: leverage unfavorable, cash
        # flow favorable/neutral -- must not fire.
        insights = [
            _insight("leverage_trend", "warning", end="2025-12-31"),
            _insight("cash_flow_health", "positive", end="2025-12-31"),
        ]
        results = generate_cross_metric_insights(insights, [])
        self.assertEqual(_by_relationship(results, "FY", "leverage_vs_cash_generation"), [])

    def test_does_not_fire_when_leverage_missing(self):
        # Simulates KO: leverage_trend absent entirely.
        insights = [_insight("cash_flow_health", "negative", end="2025-12-31")]
        results = generate_cross_metric_insights(insights, [])
        self.assertEqual(_by_relationship(results, "FY", "leverage_vs_cash_generation"), [])


class ExactEndDateMatchingTests(unittest.TestCase):
    """The critical edge case: cash_flow_health's own `end` can lag other
    Fundamentals topics within the same period_type. A rule must never
    combine two signals from different real-world periods just because
    they share a period_type."""

    def test_mismatched_end_dates_prevent_leverage_vs_cash_generation(self):
        insights = [
            _insight("leverage_trend", "warning", period_type="Q", end="2026-06-30"),
            _insight("cash_flow_health", "negative", period_type="Q", end="2026-03-31"),  # earlier end
        ]
        results = generate_cross_metric_insights(insights, [])
        self.assertEqual(_by_relationship(results, "Q", "leverage_vs_cash_generation"), [])

    def test_matching_end_dates_allow_the_same_rule_to_fire(self):
        # Same fixture, but with aligned end dates -- confirms the gate is
        # specifically the date mismatch, not something else.
        insights = [
            _insight("leverage_trend", "warning", period_type="Q", end="2026-06-30"),
            _insight("cash_flow_health", "negative", period_type="Q", end="2026-06-30"),
        ]
        results = generate_cross_metric_insights(insights, [])
        self.assertEqual(len(_by_relationship(results, "Q", "leverage_vs_cash_generation")), 1)

    def test_mismatched_end_dates_prevent_profitability_vs_liquidity(self):
        insights = [
            _insight("margin_trend", "positive", period_type="Q", end="2026-06-30"),
            _insight("current_ratio_health", "negative", period_type="Q", end="2026-03-31"),
        ]
        results = generate_cross_metric_insights(insights, [])
        self.assertEqual(_by_relationship(results, "Q", "profitability_vs_liquidity"), [])

    def test_mismatched_end_dates_prevent_leverage_vs_valuation(self):
        insights = [_insight("leverage_trend", "warning", period_type="Q", end="2026-06-30")]
        valuation_insights = [_val_insight("pb_valuation", "low", period_type="Q", end="2026-03-31")]
        results = generate_cross_metric_insights(insights, valuation_insights)
        self.assertEqual(_by_relationship(results, "Q", "leverage_vs_valuation"), [])


class FyQSeparationTests(unittest.TestCase):

    def test_fy_insight_never_combines_with_q_insight(self):
        insights = [
            _insight("margin_trend", "positive", period_type="FY", end="2025-12-31"),
            _insight("current_ratio_health", "negative", period_type="Q", end="2025-12-31"),  # same end, different period_type
        ]
        results = generate_cross_metric_insights(insights, [])
        self.assertEqual(_by_relationship(results, "FY", "profitability_vs_liquidity"), [])
        self.assertEqual(_by_relationship(results, "Q", "profitability_vs_liquidity"), [])

    def test_relationships_evaluated_independently_per_period_type(self):
        # FY diverges, Q reinforces -- both should be detected, in the
        # right bucket, without leaking into each other.
        insights = [
            _insight("revenue_growth", "positive", period_type="FY", end="2025-12-31"),
            _insight("margin_trend", "warning", period_type="FY", end="2025-12-31"),
            _insight("revenue_growth", "positive", period_type="Q", end="2026-03-31"),
            _insight("margin_trend", "positive", period_type="Q", end="2026-03-31"),
        ]
        results = generate_cross_metric_insights(insights, [])
        fy_matches = _by_relationship(results, "FY", "growth_vs_profitability")
        q_matches = _by_relationship(results, "Q", "growth_vs_profitability")
        self.assertEqual(fy_matches[0].kind, "divergence")
        self.assertEqual(q_matches[0].kind, "reinforcement")


class EmptyResultShapeTests(unittest.TestCase):

    def test_both_period_types_always_present_even_when_empty(self):
        results = generate_cross_metric_insights([], [])
        self.assertEqual(results, {"FY": [], "Q": []})

    def test_no_relationships_for_a_company_with_no_matching_signals(self):
        # Mirrors CVNA/KO's real, live result: some Insights exist, but no
        # combination satisfies any rule.
        insights = [
            _insight("revenue_growth", "neutral", end="2025-12-31"),
            _insight("margin_trend", "neutral", end="2025-12-31"),
        ]
        results = generate_cross_metric_insights(insights, [])
        self.assertEqual(results, {"FY": [], "Q": []})


class EvidenceEmbeddingTests(unittest.TestCase):
    """primary/secondary embed the real source objects whole -- never
    re-derived, never summarized."""

    def test_primary_and_secondary_are_the_exact_source_objects(self):
        margin = _insight("margin_trend", "positive", end="2025-12-31")
        current_ratio = _insight("current_ratio_health", "negative", end="2025-12-31")
        results = generate_cross_metric_insights([margin, current_ratio], [])
        match = _by_relationship(results, "FY", "profitability_vs_liquidity")[0]
        self.assertIs(match.primary, margin)
        self.assertIs(match.secondary, current_ratio)


if __name__ == "__main__":
    unittest.main()
