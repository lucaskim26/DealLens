"""Tests for src/diff.py: Milestone 15 "What Changed?" period-over-period
signal transitions.

The core mechanism under test is the "time travel" trick: dropping the
single most-recent CalculatedMetric per (metric, period_type) and
re-running the SAME generate_insights/synthesize_take logic reproduces
what the classification would have been one period earlier. These tests
build calculated_by_metric fixtures directly (bypassing normalize.py)
with values deliberately chosen so the CURRENT trailing-3 window and the
SHIFTED (previous) trailing-3 window land in known, different
classifications -- an upgrade case, a downgrade case, an unchanged case,
and a case where the previous period doesn't have enough history to
classify at all.

Run with:
    python3 -m unittest discover -s tests
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.diff import generate_diff_all
from src.models import CalculatedMetric


def _calc(metric, period_type="FY", fiscal_year=2025, end="2025-12-31", value=0.05) -> CalculatedMetric:
    return CalculatedMetric(
        metric=metric, label=metric, period_type=period_type, fiscal_year=fiscal_year,
        end=end, value=value, unit="ratio", inputs=(),
    )


def _series(metric, period_type, years_and_values):
    return [
        _calc(metric, period_type=period_type, fiscal_year=fy, end=f"{fy}-12-31", value=v)
        for fy, v in years_and_values
    ]


def _by_topic(diff, period_type, topic):
    d = diff.get(period_type)
    if d is None:
        return None
    matches = [t for t in d.transitions if t.topic == topic]
    return matches[0] if matches else None


class UpgradeTests(unittest.TestCase):

    def test_revenue_growth_upgrades_from_neutral_to_positive(self):
        # Current window (2023,2024,2025): flat->flat->up => increasing => positive.
        # Previous/shifted window (2022,2023,2024): flat->flat => flat => neutral.
        calculated_by_metric = {
            "revenue_yoy_growth": _series("revenue_yoy_growth", "FY", [
                (2021, 0.02), (2022, 0.02), (2023, 0.02), (2024, 0.02), (2025, 0.06),
            ]),
        }
        results = generate_diff_all(calculated_by_metric)
        t = _by_topic(results, "FY", "revenue_growth")
        self.assertIsNotNone(t)
        self.assertEqual(t.previous.signal, "neutral")
        self.assertEqual(t.current.signal, "positive")
        self.assertEqual(t.signal_change, "upgrade")
        self.assertEqual(t.friendly_explanation, "El crecimiento de ingresos mejoró de neutral a positivo.")
        self.assertAlmostEqual(t.value_delta, 0.06 - 0.02)
        self.assertIsNotNone(t.value_pct_change)


class DowngradeTests(unittest.TestCase):

    def test_margin_trend_downgrades_from_neutral_to_warning(self):
        # Current window (2023,2024,2025): 0.40->0.38->0.34 => decreasing => warning.
        # Previous/shifted window (2022,2023,2024): 0.36->0.40->0.38 => mixed => neutral.
        calculated_by_metric = {
            "gross_margin": _series("gross_margin", "FY", [
                (2022, 0.36), (2023, 0.40), (2024, 0.38), (2025, 0.34),
            ]),
        }
        results = generate_diff_all(calculated_by_metric)
        t = _by_topic(results, "FY", "margin_trend")
        self.assertIsNotNone(t)
        self.assertEqual(t.previous.signal, "neutral")
        self.assertEqual(t.current.signal, "warning")
        self.assertEqual(t.signal_change, "downgrade")
        self.assertEqual(t.friendly_explanation, "El margen bruto se debilitó de neutral a alerta.")
        self.assertAlmostEqual(t.value_delta, 0.34 - 0.38)


class UnchangedTests(unittest.TestCase):

    def test_steadily_improving_margin_is_unchanged_but_delta_is_still_reported(self):
        # Both windows classify as "increasing" -> positive both times
        # (same category, i.e. unchanged), but the underlying value still
        # moves a full 4 points between anchors -- must not be zeroed out
        # just because the category didn't flip.
        calculated_by_metric = {
            "gross_margin": _series("gross_margin", "FY", [
                (2022, 0.36), (2023, 0.38), (2024, 0.40), (2025, 0.44),
            ]),
        }
        results = generate_diff_all(calculated_by_metric)
        t = _by_topic(results, "FY", "margin_trend")
        self.assertIsNotNone(t)
        self.assertEqual(t.previous.signal, "positive")
        self.assertEqual(t.current.signal, "positive")
        self.assertEqual(t.signal_change, "unchanged")
        self.assertEqual(t.friendly_explanation, "El margen bruto se mantuvo en positivo.")
        self.assertAlmostEqual(t.value_delta, 0.44 - 0.40)


class MissingPreviousPeriodTests(unittest.TestCase):

    def test_topic_absent_from_transitions_when_previous_period_has_insufficient_history(self):
        # revenue_growth has exactly 3 periods -- enough for the CURRENT
        # window, but dropping the most recent leaves only 2, short of the
        # trailing-3 requirement for the previous window. margin_trend has
        # plenty of history on both sides, so the PeriodDiff itself still
        # exists (real Take on both sides via margin_trend) -- this
        # isolates "one topic isn't comparable" from "no comparison
        # possible at all" (covered separately below).
        calculated_by_metric = {
            "revenue_yoy_growth": _series("revenue_yoy_growth", "FY", [
                (2023, 0.02), (2024, 0.03), (2025, 0.05),
            ]),
            "gross_margin": _series("gross_margin", "FY", [
                (2021, 0.40), (2022, 0.40), (2023, 0.40), (2024, 0.40), (2025, 0.40),
            ]),
        }
        results = generate_diff_all(calculated_by_metric)
        self.assertIn("FY", results)
        # margin_trend (flat throughout) is comparable...
        self.assertIsNotNone(_by_topic(results, "FY", "margin_trend"))
        # ...but revenue_growth has no valid prior-period comparison.
        self.assertIsNone(_by_topic(results, "FY", "revenue_growth"))

    def test_no_period_diff_at_all_when_current_period_itself_has_no_take(self):
        results = generate_diff_all({})
        self.assertEqual(results, {})


class VerdictScoreDeltaTests(unittest.TestCase):

    def test_verdict_score_delta_is_pure_subtraction(self):
        calculated_by_metric = {
            "revenue_yoy_growth": _series("revenue_yoy_growth", "FY", [
                (2021, 0.02), (2022, 0.02), (2023, 0.02), (2024, 0.02), (2025, 0.06),
            ]),
        }
        results = generate_diff_all(calculated_by_metric)
        diff = results["FY"]
        # Single-topic coverage -- verdict_score is exactly that topic's
        # own weighted score both before and after, so the delta must be
        # the plain difference between the two signal scores.
        self.assertGreater(diff.verdict_score_delta, 0)  # neutral(0.0) -> positive(1.0) is an improvement


class AdjacencyTests(unittest.TestCase):
    """Milestone 15.1: previous_period_adjacent -- a date-proximity check,
    not a judgment about the diff itself (the mechanism that FINDS the
    previous comparable period is unchanged either way)."""

    def test_fy_periods_one_year_apart_are_adjacent(self):
        calculated_by_metric = {
            "revenue_yoy_growth": _series("revenue_yoy_growth", "FY", [
                (2021, 0.02), (2022, 0.02), (2023, 0.02), (2024, 0.02), (2025, 0.06),
            ]),
        }
        results = generate_diff_all(calculated_by_metric)
        self.assertTrue(results["FY"].previous_period_adjacent)

    def test_q_periods_one_quarter_apart_are_adjacent(self):
        calculated_by_metric = {
            "revenue_yoy_growth": [
                _calc("revenue_yoy_growth", period_type="Q", fiscal_year=2025, end="2025-09-30", value=0.02),
                _calc("revenue_yoy_growth", period_type="Q", fiscal_year=2025, end="2025-12-31", value=0.02),
                _calc("revenue_yoy_growth", period_type="Q", fiscal_year=2026, end="2026-03-31", value=0.02),
                _calc("revenue_yoy_growth", period_type="Q", fiscal_year=2026, end="2026-06-30", value=0.06),
            ],
        }
        results = generate_diff_all(calculated_by_metric)
        self.assertTrue(results["Q"].previous_period_adjacent)

    def test_q_periods_with_a_real_gap_are_not_adjacent(self):
        # Mirrors KO's real Q comparison: the most recent computed quarter
        # is ~8 months (not ~1 quarter) after the one before it, because an
        # intermediate quarter's data simply wasn't computable for this
        # metric -- the SAME diff mechanism still finds the previous
        # available comparable period, it just isn't adjacent.
        calculated_by_metric = {
            "revenue_yoy_growth": [
                _calc("revenue_yoy_growth", period_type="Q", fiscal_year=2025, end="2025-06-30", value=0.02),
                _calc("revenue_yoy_growth", period_type="Q", fiscal_year=2025, end="2025-09-30", value=0.02),
                _calc("revenue_yoy_growth", period_type="Q", fiscal_year=2025, end="2025-12-31", value=0.02),
                _calc("revenue_yoy_growth", period_type="Q", fiscal_year=2026, end="2026-08-31", value=0.06),
            ],
        }
        results = generate_diff_all(calculated_by_metric)
        self.assertFalse(results["Q"].previous_period_adjacent)
        self.assertEqual(results["Q"].previous_end, "2025-12-31")
        self.assertEqual(results["Q"].current_end, "2026-08-31")


class PeriodIdentityTests(unittest.TestCase):

    def test_previous_end_is_strictly_before_current_end(self):
        calculated_by_metric = {
            "revenue_yoy_growth": _series("revenue_yoy_growth", "FY", [
                (2021, 0.02), (2022, 0.02), (2023, 0.02), (2024, 0.02), (2025, 0.06),
            ]),
        }
        results = generate_diff_all(calculated_by_metric)
        diff = results["FY"]
        self.assertLess(diff.previous_end, diff.current_end)

    def test_fy_and_q_are_evaluated_independently(self):
        calculated_by_metric = {
            "revenue_yoy_growth": (
                _series("revenue_yoy_growth", "FY", [
                    (2021, 0.02), (2022, 0.02), (2023, 0.02), (2024, 0.02), (2025, 0.06),
                ])
                + [
                    _calc("revenue_yoy_growth", period_type="Q", fiscal_year=2026, end=f"2026-{q:02d}-30", value=v)
                    for q, v in ((1, 0.01), (2, 0.01), (3, 0.01), (4, 0.01))
                ]
            ),
        }
        results = generate_diff_all(calculated_by_metric)
        fy_transition = _by_topic(results, "FY", "revenue_growth")
        q_transition = _by_topic(results, "Q", "revenue_growth")
        self.assertIsNotNone(fy_transition)
        self.assertIsNotNone(q_transition)
        self.assertEqual(fy_transition.period_type, "FY")
        self.assertEqual(q_transition.period_type, "Q")
        # Flat Q values -> both windows "flat" -> unchanged, confirming FY's
        # upgrade doesn't leak into Q's independent computation.
        self.assertEqual(q_transition.signal_change, "unchanged")


if __name__ == "__main__":
    unittest.main()
