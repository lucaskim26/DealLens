"""Tests for src/synthesis.py: Business Quality x Valuation synthesis, and
regression tests proving the Milestone 09A work never altered Fundamentals
scoring.

Run with:
    python3 -m unittest discover -s tests
"""

from __future__ import annotations

import dataclasses
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.models import DealLensTake, SynthesisResult, ValuationInsight
from src.synthesis import classify_business_quality, classify_valuation, synthesize, synthesize_all
from src.take import synthesize_take, verdict_category

_TOPIC_FOR_METRIC = {
    "pe_ratio": "pe_valuation",
    "price_to_book": "pb_valuation",
    "fcf_yield": "fcf_yield_valuation",
}


def _take(
    period_type="FY",
    fiscal_year=2024,
    end="2024-12-31",
    verdict_score=0.0,
    dimensions_available=3,
    dimensions_expected=3,
) -> DealLensTake:
    return DealLensTake(
        period_type=period_type,
        fiscal_year=fiscal_year,
        end=end,
        bull_case=(),
        bear_case=(),
        neutral_notes=(),
        verdict_score=verdict_score,
        verdict_label="unused by synthesis -- quality is derived from verdict_score directly",
        basis="",
        dimensions_expected=dimensions_expected,
        dimensions_available=dimensions_available,
        missing_dimensions=(),
    )


def _val_insight(metric, level, period_type="FY", fiscal_year=2024, end="2024-12-31") -> ValuationInsight:
    return ValuationInsight(
        topic=_TOPIC_FOR_METRIC.get(metric, f"{metric}_valuation"),
        metric=metric,
        period_type=period_type,
        fiscal_year=fiscal_year,
        end=end,
        level=level,
        headline="",
        detail="",
        evidence=(),
    )


class BusinessQualityTests(unittest.TestCase):

    def test_strong_score_classifies_strong(self):
        bq = classify_business_quality(_take(verdict_score=0.5))
        self.assertEqual(bq.quality, "strong")

    def test_weak_score_classifies_weak(self):
        bq = classify_business_quality(_take(verdict_score=-0.6))
        self.assertEqual(bq.quality, "weak")

    def test_mid_score_classifies_mixed(self):
        bq = classify_business_quality(_take(verdict_score=0.1))
        self.assertEqual(bq.quality, "mixed")

    def test_none_take_is_unavailable(self):
        self.assertIsNone(classify_business_quality(None))

    def test_low_coverage_still_preserves_actual_category(self):
        # Test 13: low Fundamentals coverage must NOT be silently downgraded
        # or suppressed -- the category stays whatever verdict_score says,
        # with coverage carried through honestly alongside it.
        bq = classify_business_quality(_take(verdict_score=0.8, dimensions_available=1, dimensions_expected=5))
        self.assertEqual(bq.quality, "strong")
        self.assertEqual(bq.dimensions_available, 1)
        self.assertEqual(bq.dimensions_expected, 5)


class ValuationClassificationTests(unittest.TestCase):

    def test_all_cheap_classifies_cheap(self):
        insights = [
            _val_insight("pe_ratio", "low"),
            _val_insight("price_to_book", "low"),
            _val_insight("fcf_yield", "high"),  # high FCF yield = cheap, inverted vs. P/E and P/B
        ]
        val = classify_valuation(insights, "FY")
        self.assertEqual(val.direction, "cheap")
        self.assertEqual(val.metrics_available, 3)
        self.assertEqual(val.missing_metrics, ())

    def test_all_rich_classifies_rich(self):
        insights = [
            _val_insight("pe_ratio", "high"),
            _val_insight("price_to_book", "high"),
            _val_insight("fcf_yield", "low"),  # low FCF yield = rich
        ]
        val = classify_valuation(insights, "FY")
        self.assertEqual(val.direction, "rich")

    def test_all_fair_classifies_fair(self):
        insights = [
            _val_insight("pe_ratio", "fair"),
            _val_insight("price_to_book", "fair"),
            _val_insight("fcf_yield", "fair"),
        ]
        val = classify_valuation(insights, "FY")
        self.assertEqual(val.direction, "fair")

    def test_conflicting_metrics_classify_mixed(self):
        # Test 6: P/E says cheap, P/B says rich -- real, disagreeing
        # evidence must not be forced to either side.
        insights = [
            _val_insight("pe_ratio", "low"),   # cheap
            _val_insight("price_to_book", "high"),  # rich
            _val_insight("fcf_yield", "fair"),
        ]
        val = classify_valuation(insights, "FY")
        self.assertEqual(val.direction, "mixed")

    def test_zero_metrics_is_unavailable_not_fair(self):
        self.assertIsNone(classify_valuation([], "FY"))

    def test_negative_earnings_excludes_pe_but_others_still_classify(self):
        # Test 10: P/E unavailable (upstream skip for TTM EPS <= 0), P/B
        # and FCF Yield both still available and agreeing -- direction
        # should still resolve from the remaining 2, with pe_ratio visibly
        # listed as missing.
        insights = [
            _val_insight("price_to_book", "low"),
            _val_insight("fcf_yield", "high"),
        ]
        val = classify_valuation(insights, "FY")
        self.assertEqual(val.direction, "cheap")
        self.assertEqual(val.metrics_available, 2)
        self.assertEqual(val.missing_metrics, ("pe_ratio",))

    def test_negative_equity_excludes_pb_but_others_still_classify(self):
        # Test 11: mirror of the above for Price-to-Book.
        insights = [
            _val_insight("pe_ratio", "high"),
            _val_insight("fcf_yield", "low"),
        ]
        val = classify_valuation(insights, "FY")
        self.assertEqual(val.direction, "rich")
        self.assertEqual(val.missing_metrics, ("price_to_book",))

    def test_single_metric_available_still_produces_direction_with_coverage_visible(self):
        # Test 12: no arbitrary minimum -- 1 of 3 is enough to assert a
        # direction, but metrics_available must make the thin coverage
        # impossible to miss.
        val = classify_valuation([_val_insight("fcf_yield", "high")], "FY")
        self.assertEqual(val.direction, "cheap")
        self.assertEqual(val.metrics_available, 1)
        self.assertEqual(val.metrics_expected, 3)
        self.assertEqual(set(val.missing_metrics), {"pe_ratio", "price_to_book"})

    def test_unknown_metric_defaults_defensively_to_fair(self):
        # Mirrors take.py's _DEFAULT_TOPIC_WEIGHT defensive-fallback
        # convention -- an unrecognized metric shouldn't crash or silently
        # assert a direction it has no mapping for.
        val = classify_valuation([_val_insight("some_future_metric", "high")], "FY")
        self.assertEqual(val.direction, "fair")

    def test_filters_by_period_type(self):
        insights = [
            _val_insight("pe_ratio", "low", period_type="FY"),
            _val_insight("pe_ratio", "high", period_type="Q"),
        ]
        val = classify_valuation(insights, "FY")
        self.assertEqual(val.metrics_available, 1)
        self.assertEqual(val.direction, "cheap")


class SynthesizeTests(unittest.TestCase):
    """The four corners plus the middle states, per the approved test matrix."""

    def test_strong_business_cheap_valuation(self):
        result = synthesize(
            _take(verdict_score=0.6),
            [_val_insight("pe_ratio", "low"), _val_insight("price_to_book", "low"), _val_insight("fcf_yield", "high")],
            "FY",
        )
        self.assertEqual(result.business_quality.quality, "strong")
        self.assertEqual(result.valuation.direction, "cheap")
        self.assertEqual(result.label, "Calidad del negocio sólida · Cotiza barata respecto de su propia historia")

    def test_strong_business_rich_valuation(self):
        result = synthesize(
            _take(verdict_score=0.6),
            [_val_insight("pe_ratio", "high"), _val_insight("price_to_book", "high"), _val_insight("fcf_yield", "low")],
            "FY",
        )
        self.assertEqual(result.label, "Calidad del negocio sólida · Cotiza cara respecto de su propia historia")

    def test_weak_business_cheap_valuation(self):
        result = synthesize(
            _take(verdict_score=-0.6),
            [_val_insight("pe_ratio", "low"), _val_insight("price_to_book", "low"), _val_insight("fcf_yield", "high")],
            "FY",
        )
        self.assertEqual(result.label, "Calidad del negocio débil · Cotiza barata respecto de su propia historia")

    def test_weak_business_rich_valuation(self):
        result = synthesize(
            _take(verdict_score=-0.6),
            [_val_insight("pe_ratio", "high"), _val_insight("price_to_book", "high"), _val_insight("fcf_yield", "low")],
            "FY",
        )
        self.assertEqual(result.label, "Calidad del negocio débil · Cotiza cara respecto de su propia historia")

    def test_mixed_business_fair_valuation(self):
        result = synthesize(
            _take(verdict_score=0.1),
            [_val_insight("pe_ratio", "fair"), _val_insight("price_to_book", "fair"), _val_insight("fcf_yield", "fair")],
            "FY",
        )
        self.assertEqual(result.label, "Calidad del negocio mixta · Valuación en línea con su propia historia")

    def test_no_fundamentals_but_valuation_available(self):
        # Test 7: axes are independently optional -- missing Fundamentals
        # must not suppress a perfectly good Valuation read.
        result = synthesize(
            None,
            [_val_insight("pe_ratio", "low"), _val_insight("price_to_book", "low"), _val_insight("fcf_yield", "high")],
            "FY",
        )
        self.assertIsNone(result.business_quality)
        self.assertIsNotNone(result.valuation)
        self.assertEqual(result.label, "Evidencia insuficiente sobre el negocio · Cotiza barata respecto de su propia historia")

    def test_fundamentals_available_but_zero_valuation(self):
        # Test 8: mirror of the above.
        result = synthesize(_take(verdict_score=0.6), [], "FY")
        self.assertIsNotNone(result.business_quality)
        self.assertIsNone(result.valuation)
        self.assertEqual(result.label, "Calidad del negocio sólida · Evidencia de valuación insuficiente")

    def test_both_axes_unavailable_returns_none(self):
        # Test 9: mirrors synthesize_take's "never guess a verdict from
        # nothing" -- with truly no evidence on either axis, there's no
        # period identity to anchor a result to, so synthesize returns
        # None rather than a hollow "insufficient x insufficient" object.
        self.assertIsNone(synthesize(None, [], "FY"))

    def test_low_fundamentals_coverage_preserved_through_synthesis(self):
        # Test 13, exercised through the full synthesize() path.
        result = synthesize(
            _take(verdict_score=0.6, dimensions_available=2, dimensions_expected=5),
            [],
            "FY",
        )
        self.assertEqual(result.business_quality.quality, "strong")
        self.assertEqual(result.business_quality.dimensions_available, 2)
        self.assertEqual(result.business_quality.dimensions_expected, 5)

    def test_single_valuation_metric_coverage_preserved_through_synthesis(self):
        result = synthesize(_take(verdict_score=0.1), [_val_insight("fcf_yield", "high")], "FY")
        self.assertEqual(result.valuation.direction, "cheap")
        self.assertEqual(result.valuation.metrics_available, 1)


class SynthesizeAllTests(unittest.TestCase):

    def test_combines_both_period_types(self):
        takes = {
            "FY": _take(period_type="FY", verdict_score=0.6),
            "Q": _take(period_type="Q", verdict_score=-0.6, end="2024-06-30"),
        }
        insights = [
            _val_insight("pe_ratio", "low", period_type="FY"),
            _val_insight("pe_ratio", "high", period_type="Q", end="2024-06-30"),
        ]
        results = synthesize_all(takes, insights)
        self.assertIn("FY", results)
        self.assertIn("Q", results)
        self.assertEqual(results["FY"].business_quality.quality, "strong")
        self.assertEqual(results["Q"].business_quality.quality, "weak")

    def test_period_type_absent_entirely_when_both_axes_empty(self):
        results = synthesize_all({}, [])
        self.assertEqual(results, {})


class RegressionTests(unittest.TestCase):
    """Confirms Milestone 09A never touched Fundamentals scoring."""

    def test_verdict_labels_unchanged(self):
        self.assertEqual(verdict_category(0.5), "strong")
        self.assertEqual(verdict_category(0.0), "mixed")
        self.assertEqual(verdict_category(-0.5), "weak")

    def test_realistic_meli_worked_example_score_unchanged(self):
        # Same worked example as test_take.py's
        # test_realistic_meli_fy_worked_example: neutral revenue_growth +
        # warning margin_trend + positive cash_flow_health -> +0.25, Mixed.
        # Re-asserted here to prove the take.py refactor changed nothing.
        from src.models import Insight

        insights = [
            Insight(topic="revenue_growth", metric="revenue_yoy_growth", period_type="FY", fiscal_year=2024,
                    end="2024-12-31", signal="neutral", headline="", detail="", evidence=()),
            Insight(topic="margin_trend", metric="gross_margin", period_type="FY", fiscal_year=2024,
                    end="2024-12-31", signal="warning", headline="", detail="", evidence=()),
            Insight(topic="cash_flow_health", metric="free_cash_flow", period_type="FY", fiscal_year=2024,
                    end="2024-12-31", signal="positive", headline="", detail="", evidence=()),
        ]
        take = synthesize_take(insights, [], "FY")
        self.assertAlmostEqual(take.verdict_score, 0.25)
        self.assertEqual(take.verdict_label, "Fundamentos mixtos")

    def test_synthesis_result_has_no_combined_numeric_score(self):
        # Structural guarantee, not just behavioral: enumerate
        # SynthesisResult's actual fields and confirm there is no blended
        # score field anywhere -- business_quality and valuation are the
        # only content-bearing fields besides the plain-text label.
        field_names = {f.name for f in dataclasses.fields(SynthesisResult)}
        self.assertEqual(field_names, {"period_type", "fiscal_year", "end", "business_quality", "valuation", "label"})

    def test_valuation_data_does_not_alter_business_quality_classification(self):
        # A rich valuation reading alongside a strong business must not
        # shift the business_quality classification in either direction --
        # the two axes are computed independently of each other.
        take = _take(verdict_score=0.6)
        cheap_result = synthesize(take, [_val_insight("fcf_yield", "high")], "FY")
        rich_result = synthesize(take, [_val_insight("fcf_yield", "low")], "FY")
        self.assertEqual(cheap_result.business_quality.quality, rich_result.business_quality.quality)
        self.assertEqual(cheap_result.business_quality, rich_result.business_quality)


if __name__ == "__main__":
    unittest.main()
