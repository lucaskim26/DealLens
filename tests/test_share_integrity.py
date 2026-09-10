"""Milestone 15.9: diluted share count integrity.

Run with:
    python3 -m unittest discover -s tests

Three defects, three responses, and the tests below exist mostly to pin the
boundaries between them:

  unit error      two readings of one period a power of ten apart, EPS
                  unchanged -> select the correct-scale reading (R1+R2)
  stock split     two readings a split factor apart, EPS moved by 1/k ->
                  BOTH are correct on their own basis; change nothing
  basis mismatch  a share count on a different split basis than its
                  neighbours -> refuse the calculation, touch nothing (R4)
  scale suspect   one reading only, disagreeing with the annual figure by a
                  power of ten -> refuse the calculation (R3)
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.models import NormalizedFact
from src.normalize import normalize_all
from src.share_integrity import apply_confirmed_unit_corrections, share_integrity_gaps

RAW_DIR = Path(__file__).parent.parent / "data" / "raw"


def fact(*, metric="diluted_shares_outstanding", period_type="Q", fiscal_year=2017,
         fiscal_period="Q1", start="2017-01-01", end="2017-03-31", value=4_334_000_000.0,
         original_value=None, unit="shares") -> NormalizedFact:
    revised = original_value is not None
    return NormalizedFact(
        metric=metric, label=metric, statement="income_statement",
        concept="WeightedAverageNumberOfDilutedSharesOutstanding", unit=unit,
        period_type=period_type, fiscal_year=fiscal_year, fiscal_period=fiscal_period,
        start=start, end=end, value=value, form="10-Q", filed="2018-05-01",
        accession_number="accn-later", filing_fiscal_year=fiscal_year,
        filing_fiscal_period=fiscal_period,
        revision_type="material_restatement" if revised else "none",
        original_value=original_value,
        original_form="10-Q" if revised else None,
        original_filed="2017-04-27" if revised else None,
        original_accession_number="accn-original" if revised else None,
    )


def eps(*, end="2017-03-31", period_type="Q", value=0.48, original_value=None) -> NormalizedFact:
    return fact(metric="diluted_eps", period_type=period_type, end=end, value=value,
                original_value=original_value, unit="USD/shares")


class ConfirmedUnitErrorTests(unittest.TestCase):
    """R1+R2 -- the only case where a value is re-selected."""

    def test_ko_style_1e6_error_selects_the_correct_scale(self):
        # The KO shape: 4,334,000,000 originally, re-tagged as 4,334 in a
        # later comparative. EPS untouched, so it is not a split.
        facts = {
            "diluted_shares_outstanding": [
                fact(value=4_334.0, original_value=4_334_000_000.0),
                fact(end="2017-06-30", fiscal_period="Q2", value=4_330_000_000.0),
                fact(end="2017-09-29", fiscal_period="Q3", value=4_320_000_000.0),
            ],
            "diluted_eps": [eps()],
        }
        out, stats = apply_confirmed_unit_corrections(facts)
        self.assertEqual(stats["corrected"], 1)
        corrected = out["diluted_shares_outstanding"][0]
        self.assertEqual(corrected.value, 4_334_000_000.0)
        sc = corrected.scale_correction
        self.assertIsNotNone(sc)
        self.assertEqual(sc.rule, "R1+R2")
        self.assertEqual(sc.scale_factor, 1e6)
        self.assertEqual(sc.selected_value, 4_334_000_000.0)
        # The rejected observation is SET ASIDE, never deleted.
        self.assertEqual(sc.rejected_value, 4_334.0)
        self.assertEqual(sc.rejected_accession_number, "accn-later")
        self.assertEqual(sc.selected_accession_number, "accn-original")

    def test_a_real_split_is_left_alone(self):
        # 7:1 split: shares x7 AND eps x1/7. Both readings are correct on
        # their own basis, so nothing may be re-selected.
        facts = {
            "diluted_shares_outstanding": [
                fact(value=6_617_483_000.0, original_value=945_355_000.0),
                fact(end="2017-06-30", fiscal_period="Q2", value=6_600_000_000.0),
                fact(end="2017-09-29", fiscal_period="Q3", value=6_590_000_000.0),
            ],
            "diluted_eps": [eps(value=1.0, original_value=7.0)],
        }
        out, stats = apply_confirmed_unit_corrections(facts)
        self.assertEqual(stats["corrected"], 0)
        self.assertIsNone(out["diluted_shares_outstanding"][0].scale_correction)
        self.assertEqual(out["diluted_shares_outstanding"][0].value, 6_617_483_000.0)

    def test_clean_series_is_untouched(self):
        facts = {
            "diluted_shares_outstanding": [
                fact(value=4_334_000_000.0),
                fact(end="2017-06-30", fiscal_period="Q2", value=4_330_000_000.0),
                fact(end="2017-09-29", fiscal_period="Q3", value=4_320_000_000.0),
            ],
            "diluted_eps": [eps()],
        }
        out, stats = apply_confirmed_unit_corrections(facts)
        self.assertEqual(stats["corrected"], 0)
        self.assertEqual(out["diluted_shares_outstanding"], facts["diluted_shares_outstanding"])

    def test_ordinary_revision_noise_is_not_a_scale_error(self):
        # A 3% revision is not a power of ten and must not be touched.
        facts = {
            "diluted_shares_outstanding": [fact(value=4_334_000_000.0, original_value=4_200_000_000.0)],
            "diluted_eps": [eps()],
        }
        _, stats = apply_confirmed_unit_corrections(facts)
        self.assertEqual(stats["corrected"], 0)

    def test_no_correction_without_a_second_observation(self):
        # Single reading -> nothing to select between. R3 handles it later.
        facts = {"diluted_shares_outstanding": [fact(value=4_334.0)], "diluted_eps": [eps()]}
        _, stats = apply_confirmed_unit_corrections(facts)
        self.assertEqual(stats["corrected"], 0)


class ScaleSuspectAndBasisTests(unittest.TestCase):
    """R3 and R4 -- detection only. No fact is ever modified here."""

    def test_single_occurrence_scale_suspect_is_gapped_not_fixed(self):
        facts = {"diluted_shares_outstanding": [
            fact(value=4_306.0, fiscal_year=2018, end="2018-03-30"),
            fact(period_type="FY", fiscal_period="FY", fiscal_year=2018,
                 start="2018-01-01", end="2018-12-31", value=4_299_000_000.0),
        ]}
        gaps = share_integrity_gaps(facts)
        key = ("Q", "2018-03-30")
        self.assertIn(key, gaps)
        self.assertEqual(gaps[key][0], "share_count_scale_suspect")
        # The fact is untouched -- detection must not mutate.
        self.assertEqual(facts["diluted_shares_outstanding"][0].value, 4_306.0)

    def test_split_basis_mismatch_is_gapped(self):
        # The AAPL shape: one post-split annual among pre-split quarters.
        facts = {"diluted_shares_outstanding": [
            fact(end="2011-12-31", value=941_572_000.0),
            fact(end="2012-03-31", value=944_893_000.0),
            fact(period_type="FY", fiscal_period="FY", end="2012-09-29", value=6_617_483_000.0),
            fact(end="2012-12-29", value=947_217_000.0),
            fact(end="2013-03-30", value=946_035_000.0),
        ]}
        gaps = share_integrity_gaps(facts)
        self.assertIn(("FY", "2012-09-29"), gaps)
        self.assertEqual(gaps[("FY", "2012-09-29")][0], "share_count_basis_mismatch")
        # Its neighbours, which are internally consistent, are not gapped.
        self.assertNotIn(("Q", "2011-12-31"), gaps)
        self.assertNotIn(("Q", "2013-03-30"), gaps)

    def test_clean_series_produces_no_gaps(self):
        facts = {"diluted_shares_outstanding": [
            fact(end=f"201{i}-03-31", fiscal_year=2010 + i, value=4_300_000_000.0 - i * 1_000_000)
            for i in range(5)
        ]}
        self.assertEqual(share_integrity_gaps(facts), {})


class RealDataTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        if not RAW_DIR.exists() or not any(RAW_DIR.glob("CIK*.json")):
            raise unittest.SkipTest("no raw SEC data in data/raw")
        cls.by_company = {
            p.stem: normalize_all(json.loads(p.read_text()))
            for p in sorted(RAW_DIR.glob("CIK*.json"))
        }

    def test_ko_2017_q1_now_uses_the_unit_scale_value(self):
        facts, _ = self.by_company["CIK0000021344"]
        f = [x for x in facts["diluted_shares_outstanding"]
             if x.period_type == "Q" and x.end == "2017-03-31"][0]
        self.assertEqual(f.value, 4_334_000_000.0)
        self.assertIsNotNone(f.scale_correction)
        self.assertEqual(f.scale_correction.rejected_value, 4_334.0)

    def test_corrections_are_rare_and_reported(self):
        total = sum(r["scale_corrections"]["corrected"] for _, r in self.by_company.values())
        self.assertGreater(total, 0)
        self.assertLess(total, 50, "a broad correction sweep would mean the rule is too loose")

    def test_no_fact_is_deleted_by_any_rule(self):
        for cik, (facts, _) in self.by_company.items():
            raw = json.loads((RAW_DIR / f"{cik}.json").read_text())
            plain, _ = normalize_all(raw, derive=False)
            for metric, fl in plain.items():
                kept = [f for f in facts[metric] if f.derivation is None]
                self.assertEqual(len(kept), len(fl), f"{cik} {metric}: fact count changed")

    def test_concepts_are_never_switched(self):
        for cik, (facts, _) in self.by_company.items():
            concepts = {f.concept for f in facts["diluted_shares_outstanding"]}
            self.assertEqual(concepts, {"WeightedAverageNumberOfDilutedSharesOutstanding"}, cik)

    def test_aapl_fy2012_share_basis_is_detected(self):
        facts, _ = self.by_company["CIK0000320193"]
        gaps = share_integrity_gaps(facts)
        hit = [k for k in gaps if k[1] == "2012-09-29"]
        self.assertTrue(hit, "AAPL FY2012's post-split share count should be flagged")
