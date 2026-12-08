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

from src.models import CalculatedMetric, DealLensTake, SynthesisResult, ValuationInsight
from src.synthesis import (
    classify_business_quality,
    classify_valuation,
    flagged_valuation_metrics,
    split_by_period,
    synthesize,
    synthesize_all,
)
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
        self.assertEqual(field_names, {"period_type", "fiscal_year", "end", "business_quality", "valuation", "label",
             # v0.1: a disclosure of readings left out, not a score.
             "out_of_period_valuation"})

    def test_valuation_data_does_not_alter_business_quality_classification(self):
        # A rich valuation reading alongside a strong business must not
        # shift the business_quality classification in either direction --
        # the two axes are computed independently of each other.
        take = _take(verdict_score=0.6)
        cheap_result = synthesize(take, [_val_insight("fcf_yield", "high")], "FY")
        rich_result = synthesize(take, [_val_insight("fcf_yield", "low")], "FY")
        self.assertEqual(cheap_result.business_quality.quality, rich_result.business_quality.quality)
        self.assertEqual(cheap_result.business_quality, rich_result.business_quality)


class AggregateDisclosureTests(unittest.TestCase):
    """Milestone 16.2: the aggregate reading carries its own disclosure.

    The decision recorded for aggregate valuation is to DISCLOSE and not to
    exclude: a flagged metric still counts toward `metrics_available` and
    still contributes its direction, and the reading says that one of the
    metrics behind it carries a limitation. These tests pin both halves --
    that the disclosure appears, and that the arithmetic did not move."""

    def _figure(self, metric, flags=(), period_type="FY", end="2024-12-31"):
        return CalculatedMetric(
            metric=metric, label=metric, period_type=period_type,
            fiscal_year=2024, end=end, value=1.0, unit="ratio", inputs=(),
            provenance_flags=tuple(flags),
        )

    def test_a_flag_on_an_underlying_metric_is_recorded(self):
        val = classify_valuation(
            [_val_insight("pe_ratio", "low"), _val_insight("price_to_book", "low")],
            "FY",
            {"pe_ratio": ("restated_value_pre_restatement_price",)},
        )
        self.assertEqual(val.disclosed_metrics, ("pe_ratio",))

    def test_the_reading_itself_is_unchanged_by_a_flag(self):
        insights = [_val_insight("pe_ratio", "low"), _val_insight("price_to_book", "low")]
        plain = classify_valuation(insights, "FY", {})
        flagged = classify_valuation(
            insights, "FY", {"pe_ratio": ("restated_value_pre_restatement_price",)},
        )
        self.assertEqual(plain.direction, flagged.direction)
        self.assertEqual(plain.metrics_available, flagged.metrics_available)
        self.assertEqual(plain.missing_metrics, flagged.missing_metrics)

    def test_nothing_flagged_is_an_empty_tuple_not_none(self):
        # The positive statement: assessed, and clean.
        val = classify_valuation([_val_insight("pe_ratio", "low")], "FY", {})
        self.assertEqual(val.disclosed_metrics, ())

    def test_not_assessed_is_none_not_an_empty_tuple(self):
        # A caller that did not look must not produce a record that reads
        # as "clean" -- the whole point of three values rather than two.
        val = classify_valuation([_val_insight("pe_ratio", "low")], "FY")
        self.assertIsNone(val.disclosed_metrics)

    def test_a_flag_on_a_metric_this_reading_does_not_use_is_not_disclosed(self):
        val = classify_valuation(
            [_val_insight("pe_ratio", "low")], "FY",
            {"fcf_yield": ("restated_value_pre_restatement_price",)},
        )
        self.assertEqual(val.disclosed_metrics, ())

    def test_flags_are_collected_across_the_whole_series_not_just_the_latest(self):
        # A reading against a company's own trailing history rests on all of
        # it, so a flag on an earlier period still qualifies the reading.
        flagged = flagged_valuation_metrics(
            [self._figure("pe_ratio", end="2020-12-31",
                          flags=("restated_value_pre_restatement_price",)),
             self._figure("pe_ratio", end="2024-12-31")],
            "FY",
        )
        self.assertEqual(
            flagged, {"pe_ratio": ("restated_value_pre_restatement_price",)},
        )

    def test_flags_from_another_period_type_do_not_leak(self):
        flagged = flagged_valuation_metrics(
            [self._figure("pe_ratio", period_type="Q",
                          flags=("restated_value_pre_restatement_price",))],
            "FY",
        )
        self.assertEqual(flagged, {})

    def test_an_unflagged_metric_is_absent_rather_than_empty(self):
        self.assertEqual(flagged_valuation_metrics([self._figure("pe_ratio")], "FY"), {})

    def test_synthesize_all_without_figures_records_not_assessed(self):
        results = synthesize_all(
            {"FY": _take(verdict_score=0.6)}, [_val_insight("pe_ratio", "low")],
        )
        self.assertIsNone(results["FY"].valuation.disclosed_metrics)

    def test_synthesize_all_with_figures_records_the_disclosure(self):
        results = synthesize_all(
            {"FY": _take(verdict_score=0.6)},
            [_val_insight("pe_ratio", "low")],
            [self._figure("pe_ratio", flags=("restated_value_pre_restatement_price",))],
        )
        self.assertEqual(results["FY"].valuation.disclosed_metrics, ("pe_ratio",))

    def test_the_disclosure_survives_serialization(self):
        val = classify_valuation(
            [_val_insight("pe_ratio", "low")], "FY",
            {"pe_ratio": ("restated_value_pre_restatement_price",)},
        )
        import json
        round_tripped = json.loads(json.dumps(val.to_dict()))
        self.assertEqual(round_tripped["disclosed_metrics"], ["pe_ratio"])

    def test_not_assessed_survives_serialization_as_null(self):
        val = classify_valuation([_val_insight("pe_ratio", "low")], "FY")
        import json
        round_tripped = json.loads(json.dumps(val.to_dict()))
        self.assertIsNone(round_tripped["disclosed_metrics"])


if __name__ == "__main__":
    unittest.main()


class OutOfPeriodValuationTests(unittest.TestCase):
    """v0.1 integrity rule: a valuation reading of another period never
    feeds the reading of this one. The case that motivated it: AAPL's
    quarter ending 2026-06-27 read "rich" partly on a P/E from 2021-06-26."""

    CURRENT = "2026-06-27"
    OLD = "2021-06-26"

    def _q(self, metric, level, end):
        return _val_insight(metric, level, period_type="Q", fiscal_year=int(end[:4]), end=end)

    def test_an_old_multiple_does_not_feed_the_current_reading(self):
        take = _take(period_type="Q", fiscal_year=2026, end=self.CURRENT)
        result = synthesize(take, [
            self._q("pe_ratio", "high", self.OLD),       # rich, but from 2021
            self._q("price_to_book", "fair", self.CURRENT),
            self._q("fcf_yield", "fair", self.CURRENT),
        ], "Q")
        self.assertEqual(result.valuation.direction, "fair")
        self.assertEqual(result.valuation.metrics_available, 2)
        self.assertIn("pe_ratio", result.valuation.missing_metrics)
        self.assertEqual(result.valuation.end, self.CURRENT)

    def test_the_left_out_reading_is_named_with_its_own_date(self):
        take = _take(period_type="Q", fiscal_year=2026, end=self.CURRENT)
        result = synthesize(take, [
            self._q("pe_ratio", "high", self.OLD),
            self._q("price_to_book", "fair", self.CURRENT),
        ], "Q")
        self.assertEqual(
            [(o.metric, o.end) for o in result.out_of_period_valuation],
            [("pe_ratio", self.OLD)],
        )
        self.assertEqual(list(result.to_dict()["out_of_period_valuation"]),
                         [{"metric": "pe_ratio", "end": self.OLD}])

    def test_only_old_multiples_means_valuation_is_unavailable_not_inferred(self):
        take = _take(period_type="Q", fiscal_year=2026, end=self.CURRENT)
        result = synthesize(take, [self._q("pe_ratio", "high", self.OLD)], "Q")
        self.assertIsNone(result.valuation)
        self.assertIn("insuficiente", result.label)
        self.assertEqual(len(result.out_of_period_valuation), 1)

    def test_without_a_take_readings_of_different_periods_are_not_combined(self):
        current, elsewhere = split_by_period([
            self._q("pe_ratio", "high", self.OLD),
            self._q("price_to_book", "low", self.CURRENT),
        ], "Q", None)
        self.assertEqual([i.metric for i in current], ["price_to_book"])
        self.assertEqual([o.metric for o in elsewhere], ["pe_ratio"])

    def test_readings_that_match_the_period_are_untouched(self):
        take = _take(period_type="Q", fiscal_year=2026, end=self.CURRENT)
        insights = [self._q(m, "fair", self.CURRENT) for m in ("pe_ratio", "price_to_book", "fcf_yield")]
        result = synthesize(take, insights, "Q")
        self.assertEqual(result.valuation.metrics_available, 3)
        self.assertEqual(result.out_of_period_valuation, ())

    def test_other_period_type_is_ignored(self):
        take = _take(period_type="Q", fiscal_year=2026, end=self.CURRENT)
        fy = _val_insight("pe_ratio", "high", period_type="FY", end="2025-09-27")
        result = synthesize(take, [fy, self._q("price_to_book", "fair", self.CURRENT)], "Q")
        self.assertEqual(result.out_of_period_valuation, ())
