"""Tests for src/read.py: DealLens Read, Milestone 12.2.

Two things matter most here:
1. `headline` is always exactly `synthesis.label`, never re-derived.
2. The join/filter logic correctly elevates ONE Level 1 root cause per
   topic-level gap, scoped to the exact (metric, period_type) that
   shortfall applies to -- never leaking an FY cause into a Q caveat (or
   vice versa), never dumping every period-level gap, and never guessing
   a cause when no period-level gap exists to support one.

Run with:
    python3 -m unittest discover -s tests
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.models import BusinessQualityRead, EvidenceGap, SynthesisResult, ValuationRead
from src.read import generate_read, generate_reads_all


def _synthesis(
    period_type="FY", fiscal_year=2024, end="2024-12-31",
    bq_quality="mixed", bq_available=5, bq_expected=5,
    val_direction="fair", val_available=3, val_expected=3,
    include_bq=True, include_val=True,
    label="Calidad del negocio mixta · Valuación en línea con su propia historia",
) -> SynthesisResult:
    bq = BusinessQualityRead(
        period_type=period_type, fiscal_year=fiscal_year, end=end,
        quality=bq_quality, dimensions_available=bq_available, dimensions_expected=bq_expected,
    ) if include_bq else None
    val = ValuationRead(
        period_type=period_type, fiscal_year=fiscal_year, end=end,
        direction=val_direction, metrics_available=val_available, metrics_expected=val_expected,
        missing_metrics=(),
    ) if include_val else None
    return SynthesisResult(
        period_type=period_type, fiscal_year=fiscal_year, end=end,
        business_quality=bq, valuation=val, label=label,
    )


def _topic_gap(
    metric, period_type="Q", available=2, required=12, topic=None,
    reason_code="insufficient_history",
) -> EvidenceGap:
    return EvidenceGap(
        metric=metric, period_type=period_type, reason_code=reason_code,
        detail=f"insufficient trailing history for {metric}: found {available} of {required} {period_type} periods",
        topic=topic or f"{metric}_topic",
        available_observations=available, required_observations=required,
    )


def _period_gap(metric, period_type="Q", reason_code="invalid_metric_condition", **extra) -> EvidenceGap:
    return EvidenceGap(
        metric=metric, period_type=period_type, reason_code=reason_code,
        detail="period-level detail", period_label=f"{period_type} 2024-06-30", **extra,
    )


class HeadlineReuseTests(unittest.TestCase):

    def test_headline_is_exactly_synthesis_label_unmodified(self):
        synthesis = _synthesis(label="Calidad del negocio sólida · Cotiza barata respecto de su propia historia")
        read = generate_read(synthesis, [], [], "FY")
        self.assertEqual(read.headline, synthesis.label)
        self.assertEqual(read.headline, "Calidad del negocio sólida · Cotiza barata respecto de su propia historia")

    def test_none_synthesis_produces_no_read(self):
        self.assertIsNone(generate_read(None, [], [], "FY"))


class EvidenceStatusTests(unittest.TestCase):

    def test_both_axes_present(self):
        synthesis = _synthesis(bq_available=4, bq_expected=5, val_available=2, val_expected=3)
        read = generate_read(synthesis, [], [], "FY")
        self.assertEqual(read.evidence_status, "Calidad del negocio basada en 4 de 5 dimensiones. Valuación basada en 2 de 3 métricas.")

    def test_valuation_absent(self):
        synthesis = _synthesis(include_val=False)
        read = generate_read(synthesis, [], [], "FY")
        self.assertEqual(read.evidence_status, "Calidad del negocio basada en 5 de 5 dimensiones.")

    def test_business_quality_absent(self):
        synthesis = _synthesis(include_bq=False)
        read = generate_read(synthesis, [], [], "FY")
        self.assertEqual(read.evidence_status, "Valuación basada en 3 de 3 métricas.")


class CaveatJoinLogicTests(unittest.TestCase):
    """The core "alert fatigue" fix: one sentence per topic gap, naming
    the dominant period-level cause, never a list of period-level gaps."""

    def test_no_caveats_when_no_topic_gaps_for_period(self):
        synthesis = _synthesis(period_type="FY")
        read = generate_read(synthesis, [_topic_gap("pe_ratio", period_type="Q")], [], "FY")
        self.assertEqual(read.caveats, ())

    def test_caveat_with_no_matching_period_level_gaps_has_no_root_cause_clause(self):
        # The "invisible gap" case (KO's leverage_ratio, Milestone 12.1) --
        # must never guess a cause it has no record of.
        topic_gaps = [_topic_gap("leverage_ratio", period_type="FY", available=0, required=3)]
        read = generate_read(_synthesis(period_type="FY"), topic_gaps, [], "FY")
        self.assertEqual(len(read.caveats), 1)
        self.assertEqual(
            read.caveats[0],
            "Endeudamiento requiere 3 observaciones históricas para poder compararse; actualmente sólo hay 0 disponibles.",
        )
        self.assertNotIn("principalmente porque", read.caveats[0])

    def test_caveat_elevates_dominant_root_cause_from_matching_period_level_gaps(self):
        topic_gaps = [_topic_gap("pe_ratio", period_type="Q", available=2, required=12)]
        period_gaps = [
            _period_gap("pe_ratio", period_type="Q", reason_code="invalid_metric_condition"),
            _period_gap("pe_ratio", period_type="Q", reason_code="invalid_metric_condition"),
            _period_gap("pe_ratio", period_type="Q", reason_code="missing_dependency"),
        ]
        read = generate_read(_synthesis(period_type="Q"), topic_gaps, period_gaps, "Q")
        self.assertEqual(len(read.caveats), 1)
        self.assertIn("principalmente porque la métrica estuvo matemáticamente indefinida", read.caveats[0])
        # Never dumps the individual period-level entries.
        self.assertNotIn("2024-06-30", read.caveats[0])

    def test_caveat_join_is_scoped_to_matching_period_type_not_just_metric(self):
        # FY-only period-level causes must never leak into a Q caveat.
        topic_gaps = [_topic_gap("pe_ratio", period_type="Q", available=2, required=12)]
        period_gaps = [_period_gap("pe_ratio", period_type="FY", reason_code="invalid_metric_condition")]
        read = generate_read(_synthesis(period_type="Q"), topic_gaps, period_gaps, "Q")
        self.assertEqual(len(read.caveats), 1)
        self.assertNotIn("principalmente porque", read.caveats[0])

    def test_multiple_topic_gaps_produce_one_caveat_each_not_merged(self):
        topic_gaps = [
            _topic_gap("pe_ratio", period_type="Q", available=2, required=12),
            _topic_gap("price_to_book", period_type="Q", available=2, required=12),
            _topic_gap("fcf_yield", period_type="Q", available=0, required=12),
        ]
        period_gaps = [
            _period_gap("pe_ratio", period_type="Q", reason_code="invalid_metric_condition"),
            _period_gap("price_to_book", period_type="Q", reason_code="missing_dependency"),
        ]
        read = generate_read(_synthesis(period_type="Q"), topic_gaps, period_gaps, "Q")
        self.assertEqual(len(read.caveats), 3)
        self.assertTrue(any("P/E" in c and "matemáticamente indefinida" in c for c in read.caveats))
        self.assertTrue(any("Precio/valor libro" in c and "cifra complementaria" in c for c in read.caveats))
        self.assertTrue(any("Rendimiento de flujo de caja libre" in c and "principalmente porque" not in c for c in read.caveats))

    def test_non_insufficient_history_topic_gap_falls_back_to_its_own_detail(self):
        # No real call site produces this today, but generate_read must not
        # silently drop a topic-level gap with a different reason_code.
        gap = EvidenceGap(
            metric="pe_ratio", period_type="Q", reason_code="source_data_missing",
            detail="a hypothetical future topic-level cause", topic="pe_valuation",
            source_system="sec_xbrl", missing_input="pe_ratio",
        )
        read = generate_read(_synthesis(period_type="Q"), [gap], [], "Q")
        self.assertEqual(len(read.caveats), 1)
        self.assertIn("a hypothetical future topic-level cause", read.caveats[0])


class GenerateReadsAllTests(unittest.TestCase):

    def test_mirrors_synthesize_all_shape(self):
        synthesis_by_period = {"FY": _synthesis(period_type="FY")}
        reads = generate_reads_all(synthesis_by_period, [], [])
        self.assertEqual(set(reads.keys()), {"FY"})

    def test_empty_when_no_synthesis_exists(self):
        reads = generate_reads_all({}, [], [])
        self.assertEqual(reads, {})


if __name__ == "__main__":
    unittest.main()
