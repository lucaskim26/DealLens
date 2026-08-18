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

from src.context import ContextSkipReason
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


def _skip(topic, period_type="FY", reason="insufficient trailing history") -> ContextSkipReason:
    return ContextSkipReason(topic=topic, period_type=period_type, reason=reason)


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
        take = synthesize_take(insights, [], "FY")

        self.assertAlmostEqual(take.verdict_score, 0.5)
        self.assertEqual(take.verdict_label, "Strong Fundamentals")

    def test_missing_insights_do_not_dilute_the_score(self):
        # Only cash_flow_health available (weight 1.5), positive.
        # A weighted SUM divided by the full possible weight (4.0) would
        # wrongly dilute this to 1.5/4.0 = 0.375 (Mixed). The weighted
        # AVERAGE normalizes by weight actually present: 1.5/1.5 = 1.0.
        insights = [_insight("cash_flow_health", "positive")]
        take = synthesize_take(insights, [], "FY")

        self.assertAlmostEqual(take.verdict_score, 1.0)
        self.assertEqual(take.verdict_label, "Strong Fundamentals")

    def test_single_negative_topic_present_is_not_diluted_either(self):
        insights = [_insight("margin_trend", "negative")]
        take = synthesize_take(insights, [], "FY")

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
        take = synthesize_take(insights, [], "FY")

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
        take = synthesize_take(insights, [], "FY")

        self.assertAlmostEqual(take.verdict_score, 0.4)
        self.assertEqual(take.verdict_label, "Strong Fundamentals")

    def test_exact_weak_boundary_is_inclusive(self):
        # margin_trend(1.0)*negative(-1.0) + cash_flow_health(1.5)*neutral(0)
        # = -1.0 + 0 = -1.0; total weight 2.5 -> score exactly -0.4
        insights = [
            _insight("margin_trend", "negative"),
            _insight("cash_flow_health", "neutral"),
        ]
        take = synthesize_take(insights, [], "FY")

        self.assertAlmostEqual(take.verdict_score, -0.4)
        self.assertEqual(take.verdict_label, "Weak Fundamentals")

    def test_just_inside_mixed_band_above_zero(self):
        insights = [
            _insight("revenue_growth", "neutral"),
            _insight("margin_trend", "warning"),
            _insight("cash_flow_health", "positive"),
        ]
        take = synthesize_take(insights, [], "FY")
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
        take = synthesize_take(insights, [], "FY")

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
        take = synthesize_take(insights, [], "FY")

        self.assertEqual(len(take.bear_case), 2)
        self.assertEqual(take.bull_case, ())

    def test_neutral_notes_are_not_silently_dropped(self):
        insights = [_insight("revenue_growth", "neutral")]
        take = synthesize_take(insights, [], "FY")

        self.assertEqual(len(take.neutral_notes), 1)
        self.assertEqual(take.bull_case, ())
        self.assertEqual(take.bear_case, ())


class MissingPeriodTests(unittest.TestCase):

    def test_no_insights_for_period_type_returns_none(self):
        insights = [_insight("revenue_growth", "positive", period_type="Q")]
        self.assertIsNone(synthesize_take(insights, [], "FY"))

    def test_empty_insight_list_returns_none(self):
        self.assertIsNone(synthesize_take([], [], "FY"))

    def test_synthesize_takes_only_includes_period_types_with_insights(self):
        insights = [_insight("revenue_growth", "positive", period_type="FY")]
        takes = synthesize_takes(insights, [])

        self.assertIn("FY", takes)
        self.assertNotIn("Q", takes)

    def test_synthesize_takes_includes_both_when_both_present(self):
        insights = [
            _insight("revenue_growth", "positive", period_type="FY"),
            _insight("revenue_growth", "positive", period_type="Q"),
        ]
        takes = synthesize_takes(insights, [])

        self.assertIn("FY", takes)
        self.assertIn("Q", takes)


class BasisAndWeightTests(unittest.TestCase):

    def test_basis_string_is_auditable(self):
        insights = [
            _insight("revenue_growth", "positive"),
            _insight("margin_trend", "negative"),
        ]
        take = synthesize_take(insights, [], "FY")

        self.assertIn("revenue_growth: positive", take.basis)
        self.assertIn("margin_trend: negative", take.basis)
        self.assertIn(take.verdict_label, take.basis)

    def test_unknown_topic_defaults_to_weight_one(self):
        insights = [_insight("some_future_topic", "positive")]
        take = synthesize_take(insights, [], "FY")

        self.assertEqual(take.bull_case[0].weight, 1.0)
        self.assertAlmostEqual(take.verdict_score, 1.0)

    def test_financial_health_topics_are_weighted_one(self):
        # Milestone 07: current_ratio_health and leverage_trend are
        # explicitly configured at weight 1.0 (same tier as margin_trend),
        # not just falling through to the unknown-topic default -- this
        # locks in that deliberate choice.
        insights = [
            _insight("current_ratio_health", "positive"),
            _insight("leverage_trend", "warning"),
        ]
        take = synthesize_take(insights, [], "FY")

        weights = {s.topic: s.weight for s in take.bull_case + take.bear_case + take.neutral_notes}
        self.assertEqual(weights["current_ratio_health"], 1.0)
        self.assertEqual(weights["leverage_trend"], 1.0)

    def test_anchor_period_uses_latest_end_date(self):
        insights = [
            _insight("margin_trend", "positive", fiscal_year=2023, end="2023-12-31"),
            _insight("revenue_growth", "positive", fiscal_year=2024, end="2024-12-31"),
        ]
        take = synthesize_take(insights, [], "FY")

        self.assertEqual(take.fiscal_year, 2024)
        self.assertEqual(take.end, "2024-12-31")


class EvidenceCoverageTests(unittest.TestCase):
    """dimensions_expected/available/missing_dimensions surface coverage
    without touching verdict_score or verdict_label (Step 3: observability
    only, not a scoring change)."""

    def test_full_coverage_3_of_3(self):
        insights = [
            _insight("revenue_growth", "positive"),
            _insight("margin_trend", "negative"),
            _insight("cash_flow_health", "positive"),
        ]
        take = synthesize_take(insights, [], "FY")

        self.assertEqual(take.dimensions_expected, 3)
        self.assertEqual(take.dimensions_available, 3)
        self.assertEqual(take.missing_dimensions, ())
        self.assertAlmostEqual(take.verdict_score, 0.5)  # unchanged from WeightedAverageScoreTests

    def test_partial_coverage_2_of_3(self):
        insights = [
            _insight("revenue_growth", "neutral"),
            _insight("cash_flow_health", "positive"),
        ]
        skipped = [_skip("margin_trend")]
        take = synthesize_take(insights, skipped, "FY")

        self.assertEqual(take.dimensions_expected, 3)
        self.assertEqual(take.dimensions_available, 2)
        self.assertEqual(take.missing_dimensions, ("margin_trend",))
        # score formula is untouched -- weighted average over only the 2
        # topics present: revenue_growth(1.5)*neutral(0) +
        # cash_flow_health(1.5)*positive(1.0) = 1.5 / 3.0 = 0.5
        self.assertAlmostEqual(take.verdict_score, 0.5)

    def test_minimal_coverage_1_of_3(self):
        insights = [_insight("cash_flow_health", "positive")]
        skipped = [_skip("revenue_growth"), _skip("margin_trend")]
        take = synthesize_take(insights, skipped, "FY")

        self.assertEqual(take.dimensions_expected, 3)
        self.assertEqual(take.dimensions_available, 1)
        self.assertEqual(set(take.missing_dimensions), {"revenue_growth", "margin_trend"})
        # matches test_missing_insights_do_not_dilute_the_score -- coverage
        # tracking doesn't change the weighted-average result.
        self.assertAlmostEqual(take.verdict_score, 1.0)
        self.assertEqual(take.verdict_label, "Strong Fundamentals")

    def test_skips_from_a_different_period_type_are_not_counted(self):
        insights = [
            _insight("revenue_growth", "positive", period_type="FY"),
            _insight("margin_trend", "negative", period_type="FY"),
            _insight("cash_flow_health", "positive", period_type="FY"),
        ]
        skipped = [_skip("revenue_growth", period_type="Q")]
        take = synthesize_take(insights, skipped, "FY")

        self.assertEqual(take.dimensions_expected, 3)
        self.assertEqual(take.dimensions_available, 3)
        self.assertEqual(take.missing_dimensions, ())

    def test_synthesize_takes_threads_skipped_per_period_type(self):
        insights = [
            _insight("revenue_growth", "positive", period_type="FY"),
            _insight("margin_trend", "negative", period_type="FY"),
            _insight("cash_flow_health", "positive", period_type="FY"),
            _insight("revenue_growth", "positive", period_type="Q"),
        ]
        skipped = [
            _skip("margin_trend", period_type="Q"),
            _skip("cash_flow_health", period_type="Q"),
        ]
        takes = synthesize_takes(insights, skipped)

        self.assertEqual(takes["FY"].dimensions_available, 3)
        self.assertEqual(takes["FY"].missing_dimensions, ())
        self.assertEqual(takes["Q"].dimensions_available, 1)
        self.assertEqual(set(takes["Q"].missing_dimensions), {"margin_trend", "cash_flow_health"})


if __name__ == "__main__":
    unittest.main()
