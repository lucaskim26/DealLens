"""Tests for the provenance-vs-restatement rule in src/normalize.py.

Run with:
    python3 -m unittest discover -s tests
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.concept_map import METRICS_BY_KEY
from src.normalize import (
    _classify_revision,
    _derive_fiscal_labels,
    _implied_precision,
    _resolve_duplicates,
    extract_metric,
)


class ImpliedPrecisionTests(unittest.TestCase):

    def test_counts_trailing_zeros(self):
        self.assertEqual(_implied_precision(966847735), 1)      # no trailing zeros
        self.assertEqual(_implied_precision(966848000), 1000)   # 3 trailing zeros
        self.assertEqual(_implied_precision(47127964), 1)
        self.assertEqual(_implied_precision(14473000000), 1_000_000)

    def test_zero_and_non_whole_are_undefined(self):
        self.assertIsNone(_implied_precision(0))
        self.assertIsNone(_implied_precision(39.4))


class ClassifyRevisionTests(unittest.TestCase):
    """Tests using the exact real MELI examples from the precision-vs-
    restatement analysis."""

    def test_identical_value_is_none(self):
        self.assertEqual(_classify_revision(6748000000, 6748000000, "USD"), "none")

    def test_total_assets_fy2014_is_precision_change(self):
        # 966,847,735 (exact-dollar 10-K) -> 966,848,000 (nearest-$1,000 10-Q
        # comparative). Precision widened 1 -> 1,000 and the gap (265) is
        # smaller than the new precision unit: fully explained by rounding.
        self.assertEqual(
            _classify_revision(966_847_735, 966_848_000, "USD"),
            "precision_change",
        )

    def test_gross_profit_q1_2011_is_material_restatement(self):
        # 47,127,965 (10-Q) vs 47,127,964 (10-K): both values already have
        # zero trailing zeros, so precision never widened. A $1 gap with no
        # precision justification is not swept aside just for being small.
        self.assertEqual(
            _classify_revision(47_127_965, 47_127_964, "USD"),
            "material_restatement",
        )

    def test_revenue_fy2023_is_material_restatement(self):
        # 14,473,000,000 -> 15,107,000,000: both already rounded to the
        # nearest $1,000,000, so precision is unchanged -- a genuine $634M
        # revision, not explainable by rounding.
        self.assertEqual(
            _classify_revision(14_473_000_000, 15_107_000_000, "USD"),
            "material_restatement",
        )

    def test_non_usd_unit_is_always_material_if_different(self):
        # No comparable rounding convention for per-share values.
        self.assertEqual(_classify_revision(39.40, 39.41, "USD/shares"), "material_restatement")

    def test_exact_one_unit_gap_is_not_precision_change(self):
        # Boundary case: a gap equal to (not less than) the coarser
        # precision unit cannot be proven to be rounding error.
        self.assertEqual(_classify_revision(-11_252_000, -11_251_000, "USD"), "material_restatement")


class ResolveDuplicatesTests(unittest.TestCase):
    """Unit tests directly on the dedupe rule, using the real MELI examples."""

    def test_same_value_repeated_keeps_original_provenance(self):
        original = {
            "end": "2025-12-31", "val": 6748000000,
            "accn": "0001099590-26-000006", "fy": 2025, "fp": "FY",
            "form": "10-K", "filed": "2026-02-25",
        }
        comparative_1 = {
            "end": "2025-12-31", "val": 6748000000,
            "accn": "0001099590-26-000017", "fy": 2026, "fp": "Q1",
            "form": "10-Q", "filed": "2026-05-08",
        }
        comparative_2 = {
            "end": "2025-12-31", "val": 6748000000,
            "accn": "0001099590-26-000023", "fy": 2026, "fp": "Q2",
            "form": "10-Q", "filed": "2026-08-06",
        }
        raw_facts = [comparative_2, original, comparative_1]

        chosen, original_fact, revision_type, dropped = _resolve_duplicates(raw_facts, "USD")

        self.assertEqual(chosen, original)
        self.assertIsNone(original_fact)
        self.assertEqual(revision_type, "none")
        self.assertEqual(dropped, 2)

    def test_total_assets_fy2014_precision_change(self):
        original = {
            "end": "2014-12-31", "val": 966847735,
            "accn": "0001193125-15-069727", "fy": 2014, "fp": "FY",
            "form": "10-K", "filed": "2015-02-27",
        }
        later = {
            "end": "2014-12-31", "val": 966848000,
            "accn": "0001562762-15-000125", "fy": 2015, "fp": "Q1",
            "form": "10-Q", "filed": "2015-05-07",
        }
        raw_facts = [later, original]

        chosen, original_fact, revision_type, dropped = _resolve_duplicates(raw_facts, "USD")

        self.assertEqual(revision_type, "precision_change")
        self.assertEqual(chosen["val"], 966848000)
        self.assertEqual(original_fact, original)
        self.assertEqual(dropped, 1)

    def test_gross_profit_q1_2011_material_restatement(self):
        original = {
            "start": "2011-01-01", "end": "2011-03-31", "val": 47127965,
            "accn": "0000950123-11-046626", "fy": 2011, "fp": "Q1",
            "form": "10-Q", "filed": "2011-05-06",
        }
        later = {
            "start": "2011-01-01", "end": "2011-03-31", "val": 47127964,
            "accn": "0001193125-12-085292", "fy": 2011, "fp": "FY",
            "form": "10-K", "filed": "2012-02-28",
        }
        raw_facts = [original, later]

        chosen, original_fact, revision_type, dropped = _resolve_duplicates(raw_facts, "USD")

        self.assertEqual(revision_type, "material_restatement")
        self.assertEqual(chosen["val"], 47127964)
        self.assertEqual(original_fact, original)

    def test_revenue_fy2023_material_restatement(self):
        original = {
            "start": "2023-01-01", "end": "2023-12-31", "val": 14_473_000_000,
            "accn": "0001099590-24-000008", "fy": 2023, "fp": "FY",
            "form": "10-K", "filed": "2024-02-23",
        }
        later = {
            "start": "2023-01-01", "end": "2023-12-31", "val": 15_107_000_000,
            "accn": "0001099590-24-000017", "fy": 2024, "fp": "Q1",
            "form": "10-Q", "filed": "2024-05-03",
        }
        raw_facts = [original, later]

        chosen, original_fact, revision_type, dropped = _resolve_duplicates(raw_facts, "USD")

        self.assertEqual(revision_type, "material_restatement")
        self.assertEqual(chosen["val"], 15_107_000_000)
        self.assertEqual(original_fact, original)


class ExtractMetricProvenanceTests(unittest.TestCase):
    """Integration tests through extract_metric, exercising the full
    NormalizedFact shape (revision_type, original_* fields) together with
    period classification."""

    def test_instant_fact_keeps_original_10k_provenance_when_unchanged(self):
        spec = METRICS_BY_KEY["total_assets"]
        company_facts = {
            "entityName": "Test Co",
            "cik": 1,
            "facts": {
                "us-gaap": {
                    "Assets": {
                        "units": {
                            "USD": [
                                {
                                    "end": "2025-12-31", "val": 42667000000,
                                    "accn": "A", "fy": 2025, "fp": "FY",
                                    "form": "10-K", "filed": "2026-02-25",
                                },
                                {
                                    "end": "2025-12-31", "val": 42667000000,
                                    "accn": "B", "fy": 2026, "fp": "Q2",
                                    "form": "10-Q", "filed": "2026-08-06",
                                },
                            ]
                        }
                    }
                }
            },
        }

        facts, *_ = extract_metric(company_facts, spec)

        self.assertEqual(len(facts), 1)
        fact = facts[0]
        self.assertEqual(fact.period_type, "instant-FY")
        self.assertEqual(fact.value, 42667000000)
        self.assertEqual(fact.form, "10-K")
        self.assertEqual(fact.accession_number, "A")
        self.assertEqual(fact.revision_type, "none")
        self.assertIsNone(fact.original_value)
        self.assertIsNone(fact.original_form)

    def test_total_assets_fy2014_end_to_end_is_precision_change(self):
        spec = METRICS_BY_KEY["total_assets"]
        company_facts = {
            "entityName": "Test Co",
            "cik": 1,
            "facts": {
                "us-gaap": {
                    "Assets": {
                        "units": {
                            "USD": [
                                {
                                    "end": "2014-12-31", "val": 966847735,
                                    "accn": "0001193125-15-069727", "fy": 2014,
                                    "fp": "FY", "form": "10-K", "filed": "2015-02-27",
                                },
                                {
                                    "end": "2014-12-31", "val": 966848000,
                                    "accn": "0001562762-15-000125", "fy": 2015,
                                    "fp": "Q1", "form": "10-Q", "filed": "2015-05-07",
                                },
                            ]
                        }
                    }
                }
            },
        }

        facts, *_ = extract_metric(company_facts, spec)

        self.assertEqual(len(facts), 1)
        fact = facts[0]
        self.assertEqual(fact.revision_type, "precision_change")
        self.assertEqual(fact.value, 966848000)
        self.assertEqual(fact.original_value, 966847735)
        self.assertEqual(fact.original_form, "10-K")
        self.assertEqual(fact.original_filed, "2015-02-27")
        self.assertEqual(fact.original_accession_number, "0001193125-15-069727")

    def test_revenue_fy2023_end_to_end_is_material_restatement(self):
        spec = METRICS_BY_KEY["revenue"]
        company_facts = {
            "entityName": "Test Co",
            "cik": 1,
            "facts": {
                "us-gaap": {
                    "Revenues": {
                        "units": {
                            "USD": [
                                {
                                    "start": "2023-01-01", "end": "2023-12-31",
                                    "val": 14_473_000_000, "accn": "0001099590-24-000008",
                                    "fy": 2023, "fp": "FY", "form": "10-K",
                                    "filed": "2024-02-23",
                                },
                                {
                                    "start": "2023-01-01", "end": "2023-12-31",
                                    "val": 15_107_000_000, "accn": "0001099590-24-000017",
                                    "fy": 2024, "fp": "Q1", "form": "10-Q",
                                    "filed": "2024-05-03",
                                },
                            ]
                        }
                    }
                }
            },
        }

        facts, *_ = extract_metric(company_facts, spec)

        self.assertEqual(len(facts), 1)
        fact = facts[0]
        self.assertEqual(fact.period_type, "FY")
        self.assertEqual(fact.revision_type, "material_restatement")
        self.assertEqual(fact.value, 15_107_000_000)
        self.assertEqual(fact.original_value, 14_473_000_000)
        self.assertEqual(fact.original_form, "10-K")
        self.assertEqual(fact.original_filed, "2024-02-23")
        self.assertEqual(fact.original_accession_number, "0001099590-24-000008")

    def test_fiscal_period_uses_prompt_occurrence_from_a_lower_priority_concept(self):
        # MELI-shaped: the higher-priority concept ("Revenues", first in
        # revenue's fallback list) only ever reports this period as late
        # comparative data (not prompt -- fp="FY" from the containing 10-K).
        # The SAME period was tagged promptly under a lower-priority concept
        # ("SalesRevenueServicesNet") years earlier, before this filer
        # migrated tags. Value selection must still prefer "Revenues" (higher
        # priority), but fiscal_period must be derived from the genuinely
        # prompt "SalesRevenueServicesNet" occurrence, not left None just
        # because that concept lost the value fallback.
        spec = METRICS_BY_KEY["revenue"]
        company_facts = {
            "entityName": "Test Co",
            "cik": 1,
            "facts": {
                "us-gaap": {
                    "Revenues": {
                        "units": {
                            "USD": [
                                {
                                    "start": "2016-01-01", "end": "2016-03-31",
                                    "val": 157630000, "accn": "0001562762-19-000047",
                                    "fy": 2018, "fp": "FY", "form": "10-K",
                                    "filed": "2019-02-28",
                                },
                            ]
                        }
                    },
                    "SalesRevenueServicesNet": {
                        "units": {
                            "USD": [
                                {
                                    "start": "2016-01-01", "end": "2016-03-31",
                                    "val": 157630000, "accn": "0001562762-16-000383",
                                    "fy": 2016, "fp": "Q1", "form": "10-Q",
                                    "filed": "2016-05-06",
                                },
                            ]
                        }
                    },
                }
            },
        }

        facts, *_ = extract_metric(company_facts, spec)

        self.assertEqual(len(facts), 1)
        fact = facts[0]
        self.assertEqual(fact.concept, "Revenues")  # value selection unaffected
        self.assertEqual(fact.value, 157630000)
        self.assertEqual(fact.fiscal_year, 2016)
        self.assertEqual(fact.fiscal_period, "Q1")  # from the prompt SalesRevenueServicesNet occurrence


class FiscalLabelDerivationTests(unittest.TestCase):
    """Milestone 06 + robustness phase step 1: fiscal_year and
    fiscal_period both prefer the original occurrence's own SEC `fy`/`fp`
    fields over anything computed from `end`, but only within a
    structurally-plausible +-1-year bound on `fy` -- see rule 5 in
    normalize.py's module docstring, and test_implausible_original_fy_falls_back
    below for the real bug this bound exists to catch."""

    def test_calendar_fiscal_year_matches_end_year(self):
        # A calendar-FY filer (e.g. MELI): fy and end.year happen to agree.
        raw_group = [
            {"start": "2025-01-01", "end": "2025-12-31", "val": 100, "accn": "A",
             "fy": 2025, "fp": "FY", "form": "10-K", "filed": "2026-02-25"},
        ]
        fiscal_year, fiscal_period, used_fallback = _derive_fiscal_labels(raw_group, raw_group[0], "FY")
        self.assertEqual(fiscal_year, 2025)
        self.assertEqual(fiscal_period, "FY")
        self.assertFalse(used_fallback)

    def test_non_calendar_fiscal_year_uses_filers_own_label_not_end_year(self):
        # A January-year-end retailer using start-year convention: the
        # fiscal year covering 2024-02-01 -> 2025-01-31 is labeled "2024"
        # by the filer itself, even though it ENDS in calendar year 2025.
        # The old end.year-based derivation would have wrongly said 2025.
        raw_group = [
            {"start": "2024-02-01", "end": "2025-01-31", "val": 100, "accn": "A",
             "fy": 2024, "fp": "FY", "form": "10-K", "filed": "2025-03-15"},
        ]
        fiscal_year, fiscal_period, used_fallback = _derive_fiscal_labels(raw_group, raw_group[0], "FY")
        self.assertEqual(fiscal_year, 2024)
        self.assertEqual(fiscal_period, "FY")
        self.assertFalse(used_fallback)

    def test_apple_shaped_shifting_quarterly_dates_still_derive_reliably(self):
        # Apple-shaped: fiscal quarter-end dates shift by a few days every
        # year (52/53-week fiscal calendar) -- the whole point of this
        # robustness-phase fix is that fiscal_period must NOT depend on
        # (month, day) matching across years to be derived correctly for a
        # single period. Two Q1s a year apart, different (month, day),
        # both promptly filed -> both correctly labeled "Q1".
        q1_2024 = [
            {"start": "2023-09-25", "end": "2023-12-30", "val": 100, "accn": "A",
             "fy": 2024, "fp": "Q1", "form": "10-Q", "filed": "2024-02-01"},
        ]
        q1_2025 = [
            {"start": "2024-09-29", "end": "2024-12-28", "val": 120, "accn": "B",
             "fy": 2025, "fp": "Q1", "form": "10-Q", "filed": "2025-01-31"},
        ]
        fy1, fp1, fb1 = _derive_fiscal_labels(q1_2024, q1_2024[0], "Q")
        fy2, fp2, fb2 = _derive_fiscal_labels(q1_2025, q1_2025[0], "Q")
        self.assertEqual((fy1, fp1, fb1), (2024, "Q1", False))
        self.assertEqual((fy2, fp2, fb2), (2025, "Q1", False))

    def test_uses_original_occurrences_fy_not_a_later_comparative_filings_fy(self):
        # The later occurrence's `fy`/`fp` describe THAT filing's own
        # fiscal period (a 2026 Q1 10-Q), not the fact's period -- must
        # not be used, even though this occurrence is `chosen`
        # (material_restatement).
        original = {"start": "2024-01-01", "end": "2024-12-31", "val": 100, "accn": "A",
                    "fy": 2024, "fp": "FY", "form": "10-K", "filed": "2025-02-20"}
        later_restated = {"start": "2024-01-01", "end": "2024-12-31", "val": 150, "accn": "B",
                           "fy": 2026, "fp": "Q1", "form": "10-Q", "filed": "2026-05-01"}
        fiscal_year, fiscal_period, used_fallback = _derive_fiscal_labels(
            [original, later_restated], later_restated, "FY"
        )
        # from `original`, not `chosen`/later_restated's fy=2026/fp=Q1
        self.assertEqual(fiscal_year, 2024)
        self.assertEqual(fiscal_period, "FY")
        self.assertFalse(used_fallback)

    def test_implausible_original_fy_falls_back(self):
        # The real bug found running this against MELI: a pre-XBRL-mandate
        # historical period's EARLIEST xbrl-tagged occurrence isn't
        # necessarily its original 10-K -- it can be a much later filing's
        # "5-year selected financial data" comparative table, tagged only
        # once XBRL became mandatory. That later filing's `fy` describes
        # ITS OWN fiscal year (here, 2010), wildly implausible for a period
        # actually ending in 2008 -- naively trusting "earliest filed"
        # produced fiscal_year=2010 for FY2008 data. The +-1 bound catches
        # this and falls back to the calendar year of `end` instead, with
        # fiscal_period=None since there's no safe fallback for "which
        # quarter" the way there is for "which year."
        raw_group = [
            {"start": "2008-01-01", "end": "2008-12-31", "val": 100, "accn": "A",
             "fy": 2010, "fp": "FY", "form": "10-K", "filed": "2011-03-01"},
        ]
        fiscal_year, fiscal_period, used_fallback = _derive_fiscal_labels(raw_group, raw_group[0], "FY")
        self.assertEqual(fiscal_year, 2008)  # fallback: calendar year of `end`, not the implausible fy=2010
        self.assertIsNone(fiscal_period)
        self.assertTrue(used_fallback)

    def test_discrete_q4_via_next_years_q1_comparative_falls_back(self):
        # Real case found against MELI: a discrete Q4 figure is never
        # tagged in its own timely filing (the 10-K covering Q4 reports
        # the full year, not the standalone quarter) -- its only tagged
        # occurrence is the FOLLOWING year's Q1 10-Q, reporting it as a
        # sequential comparative, filed ~124 days after Q4's own end
        # (Q1's own ~90-day end, plus Q1's own ~40-day filing deadline).
        # That's within a naive 150-day window but must NOT be trusted:
        # its fy=2024/fp=Q1 describe the Q1 2024 filing, not Q4 2023.
        raw_group = [
            {"start": "2023-10-01", "end": "2023-12-31", "val": 335_000_000, "accn": "A",
             "fy": 2024, "fp": "Q1", "form": "10-Q", "filed": "2024-05-03"},  # 124 days after end
        ]
        fiscal_year, fiscal_period, used_fallback = _derive_fiscal_labels(raw_group, raw_group[0], "Q")
        self.assertEqual(fiscal_year, 2023)  # fallback: calendar year of `end`, not fy=2024
        self.assertIsNone(fiscal_period)  # NOT "Q1" -- that's the Q1 2024 filing's own period
        self.assertTrue(used_fallback)

    def test_discrete_q4_embedded_in_its_own_timely_10k_has_wrong_fp(self):
        # A second, subtler way `fp` is unreliable, found via the MELI
        # regression diff for THIS fix, not by construction: a 10-K's own
        # `fp` is always "FY" -- so a discrete Q4 figure embedded in that
        # same 10-K's "quarterly financial data" supplementary table also
        # gets tagged fp="FY", even though the fact itself is a 90-day
        # duration. This occurrence IS prompt (54 days after end) and IS
        # the fact's true original filing -- unlike the case above, this
        # isn't a comparative-table problem, it's a "fp describes the
        # filing, not the fact" problem that survives the promptness
        # filter. fy=2023 is still correct (the 10-K's own fiscal year
        # genuinely is 2023); only fp must be rejected.
        raw_group = [
            {"start": "2023-10-01", "end": "2023-12-31", "val": 4_261_000_000, "accn": "A",
             "fy": 2023, "fp": "FY", "form": "10-K", "filed": "2024-02-23"},  # 54 days after end
        ]
        fiscal_year, fiscal_period, used_fallback = _derive_fiscal_labels(raw_group, raw_group[0], "Q")
        self.assertEqual(fiscal_year, 2023)  # fy is fine -- the 10-K's fiscal year really is 2023
        self.assertIsNone(fiscal_period)  # fp="FY" is inconsistent with a 90-day-duration "Q" fact
        self.assertFalse(used_fallback)  # NOT a fallback -- fy was trustworthy, only fp was rejected

    def test_fy_exactly_one_year_off_is_still_plausible(self):
        # Boundary case: offset of exactly 1 is within bound (this is what
        # makes the January-year-end start-convention case above work) --
        # confirm the boundary is inclusive, not just "small offsets happen
        # to work."
        raw_group = [
            {"start": "2024-01-01", "end": "2024-12-31", "val": 100, "accn": "A",
             "fy": 2025, "fp": "FY", "form": "10-K", "filed": "2025-02-20"},
        ]
        fiscal_year, fiscal_period, used_fallback = _derive_fiscal_labels(raw_group, raw_group[0], "FY")
        self.assertEqual(fiscal_year, 2025)
        self.assertEqual(fiscal_period, "FY")
        self.assertFalse(used_fallback)

    def test_missing_fy_falls_back_to_end_year_and_is_flagged(self):
        raw_group = [
            {"start": "2025-01-01", "end": "2025-12-31", "val": 100, "accn": "A",
             "form": "10-K", "filed": "2026-02-25"},  # no "fy" key at all
        ]
        fiscal_year, fiscal_period, used_fallback = _derive_fiscal_labels(raw_group, raw_group[0], "FY")
        self.assertEqual(fiscal_year, 2025)  # fallback: calendar year of `end`
        self.assertIsNone(fiscal_period)
        self.assertTrue(used_fallback)

    def test_extract_metric_reports_fallback_count(self):
        spec = METRICS_BY_KEY["revenue"]
        company_facts = {
            "entityName": "Test Co",
            "cik": 1,
            "facts": {
                "us-gaap": {
                    "Revenues": {
                        "units": {
                            "USD": [
                                {"start": "2025-01-01", "end": "2025-12-31", "val": 100,
                                 "accn": "A", "form": "10-K", "filed": "2026-02-25"},  # no fy
                            ]
                        }
                    }
                }
            },
        }
        facts, _avail, _used, _dup, _unclassified, fallback_count = extract_metric(company_facts, spec)
        self.assertEqual(fallback_count, 1)
        self.assertEqual(facts[0].fiscal_year, 2025)
        self.assertIsNone(facts[0].fiscal_period)


if __name__ == "__main__":
    unittest.main()
