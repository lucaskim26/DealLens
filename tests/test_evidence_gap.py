"""Tests for the Milestone 12.1 structured evidence-gap model: EvidenceGap
(src/models.py) and the SkipReason.to_evidence_gap() / ContextSkipReason
.to_evidence_gap() conversions that build it.

Two things are checked here:
1. The reason_code invariant -- for each reason_code, exactly its own
   reason-code-specific fields are set (non-None) and every other
   reason-code-specific field is None. This is checked both against
   directly-constructed fixtures (every code) and against gaps produced by
   actually running real calculations.py/valuation.py/context.py functions
   on fixture data (a representative sample per module), so a call site
   that forgot to set reason_code correctly would fail here, not just a
   hand-built object.
2. SkipReason/ContextSkipReason -> EvidenceGap field mapping is exact,
   including the reason -> detail rename.

Run with:
    python3 -m unittest discover -s tests
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.calculations import (
    SkipReason,
    compute_free_cash_flow,
    compute_margin,
    compute_yoy_growth,
    detect_ytd_only_periods,
)
from src.context import ContextSkipReason, generate_insights
from src.models import EvidenceGap, NormalizedFact
from src.valuation import compute_fcf_yield, compute_pe_ratio, compute_price_to_book

# The reason-code-specific fields on EvidenceGap -- everything NOT in this
# set (metric, period_type, reason_code, detail, topic, period_label) is
# level/identity information, not reason-code-specific, and is exempt from
# the invariant.
_CODE_SPECIFIC_FIELDS = frozenset({
    "source_system", "missing_input", "available_observations",
    "required_observations", "observed_value", "condition", "available_alternative",
})

_REQUIRED_FIELDS_BY_CODE: dict[str, frozenset[str]] = {
    "source_data_missing": frozenset({"source_system", "missing_input"}),
    "insufficient_history": frozenset({"available_observations", "required_observations"}),
    "invalid_metric_condition": frozenset({"observed_value", "condition"}),
    "missing_dependency": frozenset({"missing_input"}),
    "intentional_not_derived": frozenset({"available_alternative"}),
}


def _assert_invariant(test: unittest.TestCase, gap: EvidenceGap) -> None:
    required = _REQUIRED_FIELDS_BY_CODE[gap.reason_code]
    for field in _CODE_SPECIFIC_FIELDS:
        value = getattr(gap, field)
        if field in required:
            test.assertIsNotNone(value, f"{gap.reason_code}: expected {field} to be set, got None")
        else:
            test.assertIsNone(value, f"{gap.reason_code}: expected {field} to be None, got {value!r}")


def _fact(
    metric="revenue", period_type="FY", fiscal_year=2024, fiscal_period="FY",
    start="2024-01-01", end="2024-12-31", value=1000.0, **overrides,
) -> NormalizedFact:
    defaults = dict(
        metric=metric, label=metric, statement="income_statement", concept="TestConcept",
        unit="USD", period_type=period_type, fiscal_year=fiscal_year, fiscal_period=fiscal_period,
        start=start, end=end, value=value, form="10-K", filed="2024-02-01", accession_number="A",
        filing_fiscal_year=fiscal_year, filing_fiscal_period="FY", revision_type="none",
        original_value=None, original_form=None, original_filed=None, original_accession_number=None,
    )
    defaults.update(overrides)
    return NormalizedFact(**defaults)


class ReasonCodeInvariantOnFixturesTests(unittest.TestCase):
    """The invariant checked against one hand-built EvidenceGap per code."""

    def test_source_data_missing(self):
        gap = EvidenceGap(
            metric="pe_ratio", period_type="Q", reason_code="source_data_missing",
            detail="no cached market price", source_system="market_data", missing_input="market_price",
        )
        _assert_invariant(self, gap)

    def test_insufficient_history(self):
        gap = EvidenceGap(
            metric="pe_ratio", period_type="Q", reason_code="insufficient_history",
            detail="se encontraron 2 de los 12", available_observations=2, required_observations=12,
        )
        _assert_invariant(self, gap)

    def test_invalid_metric_condition(self):
        gap = EvidenceGap(
            metric="pe_ratio", period_type="FY", reason_code="invalid_metric_condition",
            detail="TTM EPS negative", condition="non_positive_ttm_eps", observed_value=-15.74,
        )
        _assert_invariant(self, gap)

    def test_missing_dependency(self):
        gap = EvidenceGap(
            metric="price_to_book", period_type="Q", reason_code="missing_dependency",
            detail="no matching diluted_shares_outstanding", missing_input="diluted_shares_outstanding",
        )
        _assert_invariant(self, gap)

    def test_intentional_not_derived(self):
        gap = EvidenceGap(
            metric="fcf_yield", period_type="Q", reason_code="intentional_not_derived",
            detail="YTD data exists but was not converted", available_alternative="YTD-H1 cumulative exists",
        )
        _assert_invariant(self, gap)

    def test_invariant_rejects_a_wrongly_populated_gap(self):
        # A gap claiming insufficient_history but with invalid_metric_condition's
        # fields set instead -- the invariant must catch this, not just pass
        # anything with a recognized reason_code.
        gap = EvidenceGap(
            metric="pe_ratio", period_type="Q", reason_code="insufficient_history",
            detail="wrong fields set", condition="non_positive_ttm_eps", observed_value=-1.0,
        )
        with self.assertRaises(AssertionError):
            _assert_invariant(self, gap)


class SkipReasonConversionTests(unittest.TestCase):
    """SkipReason.to_evidence_gap() maps every field correctly, including
    the reason -> detail rename, and period_label (not topic) is set."""

    def test_conversion_preserves_all_fields(self):
        skip = SkipReason(
            metric="pe_ratio", period_label="Q 2024-03-31", reason="TTM diluted EPS is negative (-2.35)",
            reason_code="invalid_metric_condition", period_type="Q",
            condition="non_positive_ttm_eps", observed_value=-2.35,
        )
        gap = skip.to_evidence_gap()
        self.assertEqual(gap.metric, "pe_ratio")
        self.assertEqual(gap.period_type, "Q")
        self.assertEqual(gap.reason_code, "invalid_metric_condition")
        self.assertEqual(gap.detail, "TTM diluted EPS is negative (-2.35)")
        self.assertEqual(gap.period_label, "Q 2024-03-31")
        self.assertIsNone(gap.topic)
        self.assertEqual(gap.condition, "non_positive_ttm_eps")
        self.assertEqual(gap.observed_value, -2.35)
        _assert_invariant(self, gap)


class ContextSkipReasonConversionTests(unittest.TestCase):
    """ContextSkipReason.to_evidence_gap() sets topic (not period_label)."""

    def test_conversion_preserves_all_fields(self):
        skip = ContextSkipReason(
            topic="pe_valuation", period_type="Q", reason="historial insuficiente para pe_ratio: se encontraron 2 de los 12",
            reason_code="insufficient_history", metric="pe_ratio",
            available_observations=2, required_observations=12,
        )
        gap = skip.to_evidence_gap()
        self.assertEqual(gap.metric, "pe_ratio")
        self.assertEqual(gap.period_type, "Q")
        self.assertEqual(gap.reason_code, "insufficient_history")
        self.assertEqual(gap.detail, "historial insuficiente para pe_ratio: se encontraron 2 de los 12")
        self.assertEqual(gap.topic, "pe_valuation")
        self.assertIsNone(gap.period_label)
        self.assertEqual(gap.available_observations, 2)
        self.assertEqual(gap.required_observations, 12)
        _assert_invariant(self, gap)

    def test_default_construction_still_works_unchanged(self):
        # The exact call shape tests/test_take.py's _skip() helper already
        # uses -- must keep working with zero changes for this refactor to
        # be truly additive.
        skip = ContextSkipReason(topic="margin_trend", period_type="FY", reason="historial insuficiente")
        self.assertEqual(skip.reason_code, "insufficient_history")
        self.assertEqual(skip.metric, "")
        self.assertIsNone(skip.available_observations)


class RealCallSitesProduceValidGapsTests(unittest.TestCase):
    """Runs actual calculations.py/valuation.py functions against fixture
    data engineered to trigger each reason_code, and checks the real
    SkipReason each one returns converts to an invariant-satisfying,
    correctly-coded EvidenceGap -- catches a call site that set the wrong
    reason_code, not just a missing one (the AST-based sanity check during
    implementation only confirmed reason_code was set at all)."""

    def test_compute_margin_missing_dependency(self):
        facts = {"revenue": [_fact(metric="revenue", end="2024-12-31")]}
        _results, skipped = compute_margin(facts, "revenue", "cost_of_goods", "gross_margin", "Gross Margin")
        self.assertEqual(len(skipped), 1)
        gap = skipped[0].to_evidence_gap()
        self.assertEqual(gap.reason_code, "missing_dependency")
        self.assertEqual(gap.missing_input, "cost_of_goods")
        _assert_invariant(self, gap)

    def test_compute_margin_invalid_metric_condition(self):
        facts = {
            "revenue": [_fact(metric="revenue", value=1000.0, end="2024-12-31")],
            "cost_of_goods": [_fact(metric="cost_of_goods", value=0.0, end="2024-12-31")],
        }
        _results, skipped = compute_margin(facts, "revenue", "cost_of_goods", "gross_margin", "Gross Margin")
        self.assertEqual(len(skipped), 1)
        gap = skipped[0].to_evidence_gap()
        self.assertEqual(gap.reason_code, "invalid_metric_condition")
        self.assertEqual(gap.condition, "zero_denominator")
        self.assertEqual(gap.observed_value, 0.0)
        _assert_invariant(self, gap)

    def test_compute_yoy_growth_source_data_missing(self):
        facts = {"revenue": [_fact(metric="revenue", fiscal_year=2024, end="2024-12-31")]}
        _results, skipped = compute_yoy_growth(facts, "revenue", "Revenue")
        self.assertEqual(len(skipped), 1)
        gap = skipped[0].to_evidence_gap()
        self.assertEqual(gap.reason_code, "source_data_missing")
        self.assertEqual(gap.source_system, "sec_xbrl")
        self.assertEqual(gap.missing_input, "revenue")
        _assert_invariant(self, gap)

    def test_compute_free_cash_flow_missing_dependency(self):
        facts = {"cash_flow_from_operations": [_fact(metric="cash_flow_from_operations", end="2024-12-31")]}
        _results, skipped, _warnings = compute_free_cash_flow(facts)
        self.assertEqual(len(skipped), 1)
        gap = skipped[0].to_evidence_gap()
        self.assertEqual(gap.reason_code, "missing_dependency")
        self.assertEqual(gap.missing_input, "capital_expenditures")
        _assert_invariant(self, gap)

    def test_compute_pe_ratio_invalid_metric_condition_on_negative_eps(self):
        facts = {"diluted_eps": [_fact(metric="diluted_eps", value=-5.0, period_type="FY", end="2024-12-31")]}
        _results, skipped = compute_pe_ratio(facts, prices=[])
        self.assertEqual(len(skipped), 1)
        gap = skipped[0].to_evidence_gap()
        self.assertEqual(gap.reason_code, "invalid_metric_condition")
        self.assertEqual(gap.condition, "non_positive_ttm_eps")
        self.assertEqual(gap.observed_value, -5.0)
        _assert_invariant(self, gap)

    def test_compute_price_to_book_missing_dependency_on_unmatched_shares(self):
        facts = {
            "shareholders_equity": [_fact(
                metric="shareholders_equity", value=1000.0, period_type="instant-FY",
                fiscal_period="FY", end="2024-12-31",
            )],
        }
        _results, skipped = compute_price_to_book(facts, prices=[])
        self.assertEqual(len(skipped), 1)
        gap = skipped[0].to_evidence_gap()
        self.assertEqual(gap.reason_code, "missing_dependency")
        self.assertEqual(gap.missing_input, "diluted_shares_outstanding")
        _assert_invariant(self, gap)

    def test_detect_ytd_only_periods_intentional_not_derived(self):
        facts = {"cash_flow_from_operations": [_fact(
            metric="cash_flow_from_operations", period_type="YTD-H1", fiscal_period="Q2",
            fiscal_year=2025, start="2025-01-01", end="2025-06-30", value=261_000_000,
        )]}
        skipped = detect_ytd_only_periods(facts, "cash_flow_from_operations")
        self.assertEqual(len(skipped), 1)
        gap = skipped[0].to_evidence_gap()
        self.assertEqual(gap.reason_code, "intentional_not_derived")
        self.assertIsNotNone(gap.available_alternative)
        _assert_invariant(self, gap)

    def test_generate_insights_insufficient_history(self):
        # No calculated data at all -- every rule falls through to
        # _insufficient_history_reason for both period types.
        _insights, skipped = generate_insights({})
        self.assertTrue(len(skipped) > 0)
        for skip in skipped:
            gap = skip.to_evidence_gap()
            self.assertEqual(gap.reason_code, "insufficient_history")
            self.assertEqual(gap.available_observations, 0)
            _assert_invariant(self, gap)


class PeriodEndJoinKeyTests(unittest.TestCase):
    """S3. A period-level gap must carry the MACHINE key for its period.

    The frontend joins a gap to the series it explains on
    (metric, period_type, end). `period_label` cannot supply that: it reads
    "Q 2009-12-31" for a quarter but "FY2008" for a year, and a fiscal year
    is not the calendar year of `end` for AAPL, NKE, MU or SBUX. Parsing
    the label would mis-join exactly those companies, and silently. So the
    engine emits `end` and the client never guesses.
    """

    def test_margin_gap_carries_the_period_end(self):
        facts = {"revenue": [_fact(metric="revenue", end="2024-12-31")]}
        _results, skipped = compute_margin(
            facts, "revenue", "cost_of_goods", "gross_margin", "Gross Margin"
        )
        self.assertEqual(skipped[0].to_evidence_gap().end, "2024-12-31")

    def test_an_annual_gap_carries_the_end_not_the_fiscal_year(self):
        """The case label-parsing would get wrong: a non-calendar fiscal
        year whose label says 2024 while the period ends in 2024-09-28."""
        facts = {"revenue": [_fact(metric="revenue", period_type="FY",
                                   fiscal_year=2024, start="2023-10-01",
                                   end="2024-09-28")]}
        _results, skipped = compute_margin(
            facts, "revenue", "cost_of_goods", "gross_margin", "Gross Margin"
        )
        gap = skipped[0].to_evidence_gap()
        self.assertEqual(gap.period_label, "FY2024")
        self.assertEqual(gap.end, "2024-09-28")

    def test_yoy_gap_carries_the_current_periods_end(self):
        facts = {"revenue": [_fact(metric="revenue", end="2024-12-31",
                                   fiscal_period="Q4", period_type="Q")]}
        _results, skipped = compute_yoy_growth(facts, "revenue", "Revenue")
        self.assertTrue(skipped)
        self.assertEqual(skipped[0].to_evidence_gap().end, "2024-12-31")

    def test_free_cash_flow_gap_carries_the_period_end(self):
        facts = {"cash_flow_from_operations": [
            _fact(metric="cash_flow_from_operations", end="2024-12-31")]}
        _results, skipped, _warnings = compute_free_cash_flow(facts)
        self.assertEqual(skipped[0].to_evidence_gap().end, "2024-12-31")

    def test_intentional_not_derived_gap_carries_the_period_end(self):
        facts = {"revenue": [_fact(metric="revenue", period_type="YTD-H1",
                                   fiscal_period="Q2", end="2024-06-30")]}
        gaps = detect_ytd_only_periods(facts, "revenue")
        self.assertTrue(gaps)
        self.assertEqual(gaps[0].to_evidence_gap().end, "2024-06-30")

    def test_a_topic_level_gap_has_no_end_because_it_names_no_period(self):
        """ContextSkipReason describes a whole period_type. None here means
        "no reason recorded for this period", which a consumer must never
        read as a match."""
        gap = ContextSkipReason(
            topic="revenue_growth", period_type="FY",
            reason="found 1 of 3 required observations",
        ).to_evidence_gap()
        self.assertIsNone(gap.end)
        self.assertIsNone(gap.period_label)
        self.assertEqual(gap.topic, "revenue_growth")

    def test_end_defaults_to_none_so_an_unset_site_is_never_a_false_match(self):
        gap = SkipReason(
            metric="gross_margin", period_label="FY2024", reason="x",
            reason_code="missing_dependency", period_type="FY",
        ).to_evidence_gap()
        self.assertIsNone(gap.end)

    def test_every_period_level_gap_from_a_real_valuation_run_carries_an_end(self):
        """The invariant the frontend depends on, asserted over whole runs
        rather than one site at a time."""
        facts = {
            "diluted_eps": [_fact(metric="diluted_eps", value=-1.0,
                                  period_type="FY", end="2024-12-31")],
            "shareholders_equity": [_fact(metric="shareholders_equity", value=0.0,
                                          period_type="instant-FY", end="2024-12-31")],
        }
        for _results, skipped in (
            compute_pe_ratio(facts, []),
            compute_price_to_book(facts, []),
        ):
            self.assertTrue(skipped)
            for reason in skipped:
                gap = reason.to_evidence_gap()
                self.assertIsNotNone(
                    gap.end, f"{gap.metric} {gap.period_label} has no join key"
                )


if __name__ == "__main__":
    unittest.main()
