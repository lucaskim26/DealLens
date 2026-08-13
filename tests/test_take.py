"""Tests for src/take.py: weighted-average scoring, threshold boundaries,
and robustness to missing insights.

Run with:
    python3 -m unittest discover -s tests
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.take import synthesize_take, synthesize_takes
from src.models import Insight


def _insight(topic, signal, period_type="FY", fiscal_year=2024, end="2024-12-31", headline=None) -> Insight:
    return Insight(
        topic=topic,
        metric=f"{topic}_metric",
        period_type=period_type,
        fiscal_year=fiscal_year,
        end=end,
        signal=signal,
        headline=headline or f"{topic} is {signal}",
        detail="detail",
        evidence=(),
    )


class WeightedAverageScoreTests(unittest.TestCase):

    def test_all_three_topics_known_score(self):
        # revenue_growth(1.5)*positive(1.0) + margin_trend(1.0)*negative(-1.0)
        # + cash_flow_health(1.5)*positive(1.0) = 1.5 - 1.0 + 1.5 = 2.0
        # total weight = 4.0 -> score = 0.5
        insights = [
            _insight("revenue_growth", "positive"),
            _insight("margin_trend", "negative"),
            _insight("cash_flow_health", "positive"),
        ]
        take = synthesize_take(insights, "FY")

        self.assertAlmostEqual(take.verdict_score, 0.5)
        self.assertEqual(take.verdict_label, "Strong Fundamentals")

    def test_missing_insights_do_not_dilute_the_score(self):
        # Only cash_flow_health available (weight 1.5), positive.
        # A weighted SUM divided by the full possible weight (4.0) would
        # wrongly dilute this to 1.5/4.0 = 0.375 (Mixed). The weighted
        # AVERAGE normalizes by weight actually present: 1.5/1.5 = 1.0.
        insights = [_insight("cash_flow_health", "positive")]
        take = synthesize_take(insights, "FY")

        self.assertAlmostEqual(take.verdict_score, 1.0)
        self.assertEqual(take.verdict_label, "Strong Fundamentals")

    def test_single_negative_topic_present_is_not_diluted_either(self):
        insights = [_insight("margin_trend", "negative")]
        take = synthesize_take(insights, "FY")

        self.assertAlmostEqual(take.verdict_score, -1.0)
        self.assertEqual(take.verdict_label, "Weak Fundamentals")

    def test_realistic_meli_fy_worked_example(self):
        # From the design proposal: neutral revenue growth + warning margin
        # + positive FCF -> 0.25, Mixed (strong FCF alone doesn't overcome
        # real margin compression and inconclusive growth).
        insights = [
            _insight("revenue_growth", "neutral"),
            _insight("margin_trend", "warning"),
            _insight("cash_flow_health", "positive"),
        ]
        take = synthesize_take(insights, "FY")

        self.assertAlmostEqual(take.verdict_score, 0.25)
        self.assertEqual(take.verdict_label, "Mixed Fundamentals")


class ThresholdBoundaryTests(unittest.TestCase):

    def test_exact_strong_boundary_is_inclusive(self):
        # margin_trend(1.0)*warning(-0.5) + cash_flow_health(1.5)*positive(1.0)
        # = -0.5 + 1.5 = 1.0; total weight 2.5 -> score exactly 0.4
        insights = [
            _insight("margin_trend", "warning"),
            _insight("cash_flow_health", "positive"),
        ]
        take = synthesize_take(insights, "FY")

        self.assertAlmostEqual(take.verdict_score, 0.4)
        self.assertEqual(take.verdict_label, "Strong Fundamentals")

    def test_exact_weak_boundary_is_inclusive(self):
        # margin_trend(1.0)*negative(-1.0) + cash_flow_health(1.5)*neutral(0)
        # = -1.0 + 0 = -1.0; total weight 2.5 -> score exactly -0.4
        insights = [
            _insight("margin_trend", "negative"),
            _insight("cash_flow_health", "neutral"),
        ]
        take = synthesize_take(insights, "FY")

        self.assertAlmostEqual(take.verdict_score, -0.4)
        self.assertEqual(take.verdict_label, "Weak Fundamentals")

    def test_just_inside_mixed_band_above_zero(self):
        insights = [
            _insight("revenue_growth", "neutral"),
            _insight("margin_trend", "warning"),
            _insight("cash_flow_health", "positive"),
        ]
        take = synthesize_take(insights, "FY")
        self.assertLess(take.verdict_score, 0.4)
        self.assertGreater(take.verdict_score, -0.4)
        self.assertEqual(take.verdict_label, "Mixed Fundamentals")


class BullBearNeutralPartitionTests(unittest.TestCase):

    def test_signals_are_partitioned_correctly(self):
        insights = [
            _insight("revenue_growth", "positive", headline="Revenue growth is accelerating"),
            _insight("margin_trend", "warning", headline="Gross margin is compressing"),
            _insight("cash_flow_health", "neutral", headline="Free cash flow is inconsistent"),
        ]
        take = synthesize_take(insights, "FY")

        self.assertEqual(len(take.bull_case), 1)
        self.assertEqual(take.bull_case[0].topic, "revenue_growth")

        self.assertEqual(len(take.bear_case), 1)
        self.assertEqual(take.bear_case[0].topic, "margin_trend")

        self.assertEqual(len(take.neutral_notes), 1)
        self.assertEqual(take.neutral_notes[0].topic, "cash_flow_health")

    def test_negative_and_warning_both_land_in_bear_case(self):
        insights = [
            _insight("margin_trend", "warning"),
            _insight("cash_flow_health", "negative"),
        ]
        take = synthesize_take(insights, "FY")

        self.assertEqual(len(take.bear_case), 2)
        self.assertEqual(take.bull_case, ())

    def test_neutral_notes_are_not_silently_dropped(self):
        insights = [_insight("revenue_growth", "neutral")]
        take = synthesize_take(insights, "FY")

        self.assertEqual(len(take.neutral_notes), 1)
        self.assertEqual(take.bull_case, ())
        self.assertEqual(take.bear_case, ())


class MissingPeriodTests(unittest.TestCase):

    def test_no_insights_for_period_type_returns_none(self):
        insights = [_insight("revenue_growth", "positive", period_type="Q")]
        self.assertIsNone(synthesize_take(insights, "FY"))

    def test_empty_insight_list_returns_none(self):
        self.assertIsNone(synthesize_take([], "FY"))

    def test_synthesize_takes_only_includes_period_types_with_insights(self):
        insights = [_insight("revenue_growth", "positive", period_type="FY")]
        takes = synthesize_takes(insights)

        self.assertIn("FY", takes)
        self.assertNotIn("Q", takes)

    def test_synthesize_takes_includes_both_when_both_present(self):
        insights = [
            _insight("revenue_growth", "positive", period_type="FY"),
            _insight("revenue_growth", "positive", period_type="Q"),
        ]
        takes = synthesize_takes(insights)

        self.assertIn("FY", takes)
        self.assertIn("Q", takes)


class BasisAndWeightTests(unittest.TestCase):

    def test_basis_string_is_auditable(self):
        insights = [
            _insight("revenue_growth", "positive"),
            _insight("margin_trend", "negative"),
        ]
        take = synthesize_take(insights, "FY")

        self.assertIn("revenue_growth: positive", take.basis)
        self.assertIn("margin_trend: negative", take.basis)
        self.assertIn(take.verdict_label, take.basis)

    def test_unknown_topic_defaults_to_weight_one(self):
        insights = [_insight("some_future_topic", "positive")]
        take = synthesize_take(insights, "FY")

        self.assertEqual(take.bull_case[0].weight, 1.0)
        self.assertAlmostEqual(take.verdict_score, 1.0)

    def test_anchor_period_uses_latest_end_date(self):
        insights = [
            _insight("margin_trend", "positive", fiscal_year=2023, end="2023-12-31"),
            _insight("revenue_growth", "positive", fiscal_year=2024, end="2024-12-31"),
        ]
        take = synthesize_take(insights, "FY")

        self.assertEqual(take.fiscal_year, 2024)
        self.assertEqual(take.end, "2024-12-31")


if __name__ == "__main__":
    unittest.main()
