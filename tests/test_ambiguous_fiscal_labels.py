"""Ambiguous fiscal-period labels, and the YoY mispairing they caused.

Run with:
    python3 -m unittest discover -s tests

Background. SEC's own `fp` field is sometimes wrong -- it tagged AT&T's
September 2021 quarter "Q2" and NVIDIA's August 2010 quarter "Q3". Rule 5 in
normalize.py accepts a promptly-filed occurrence's `fp` after checking it
against _EXPECTED_FISCAL_PERIODS, but that check validates SHAPE (is "Q2" a
legal label for a 90-day period?) and not IDENTITY (is THIS the second
quarter?), so a misfiled label passes.

The consequence was not a missing number but a wrong one: two periods sharing
a label collided in calculations.py's YoY index, the last write won, and the
displaced quarter's growth was measured against the wrong period.
"""

from __future__ import annotations

import collections
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.calculations import compute_yoy_growth
from src.models import NormalizedFact
from src.normalize import normalize_all, suppress_ambiguous_fiscal_periods

RAW_DIR = Path(__file__).parent.parent / "data" / "raw"


def fact(*, start: str, end: str, fiscal_year: int, fiscal_period: str | None,
         value: float, period_type: str = "Q", metric: str = "revenue") -> NormalizedFact:
    return NormalizedFact(
        metric=metric, label="Revenue", statement="income_statement",
        concept="Revenues", unit="USD", period_type=period_type,
        fiscal_year=fiscal_year, fiscal_period=fiscal_period,
        start=start, end=end, value=value, form="10-Q", filed=end,
        accession_number=f"accn-{end}", filing_fiscal_year=fiscal_year,
        filing_fiscal_period=fiscal_period, revision_type="none",
        original_value=None, original_form=None, original_filed=None,
        original_accession_number=None,
    )


class SuppressAmbiguousLabelsTests(unittest.TestCase):

    def test_two_periods_claiming_one_label_both_become_none(self):
        facts = [
            fact(start="2021-04-01", end="2021-06-30", fiscal_year=2021, fiscal_period="Q2", value=35_740.0),
            fact(start="2021-07-01", end="2021-09-30", fiscal_year=2021, fiscal_period="Q2", value=31_326.0),
        ]
        out, suppressed = suppress_ambiguous_fiscal_periods(facts)
        self.assertEqual(suppressed, 2)
        self.assertEqual([f.fiscal_period for f in out], [None, None])
        # Nothing else moves: no fact dropped, no value, year or type altered.
        self.assertEqual([f.value for f in out], [35_740.0, 31_326.0])
        self.assertEqual([f.fiscal_year for f in out], [2021, 2021])
        self.assertEqual([f.period_type for f in out], ["Q", "Q"])
        self.assertEqual([(f.start, f.end) for f in out],
                         [("2021-04-01", "2021-06-30"), ("2021-07-01", "2021-09-30")])

    def test_legitimate_labels_are_untouched(self):
        facts = [
            fact(start="2021-01-01", end="2021-03-31", fiscal_year=2021, fiscal_period="Q1", value=1.0),
            fact(start="2021-04-01", end="2021-06-30", fiscal_year=2021, fiscal_period="Q2", value=2.0),
            fact(start="2021-07-01", end="2021-09-30", fiscal_year=2021, fiscal_period="Q3", value=3.0),
        ]
        out, suppressed = suppress_ambiguous_fiscal_periods(facts)
        self.assertEqual(suppressed, 0)
        self.assertEqual([f.fiscal_period for f in out], ["Q1", "Q2", "Q3"])
        self.assertIs(out, facts)  # untouched list, not a rebuilt copy

    def test_same_label_in_different_fiscal_years_is_not_ambiguous(self):
        # "Q2" appears twice, but one per year -- exactly as it should.
        facts = [
            fact(start="2020-04-01", end="2020-06-30", fiscal_year=2020, fiscal_period="Q2", value=1.0),
            fact(start="2021-04-01", end="2021-06-30", fiscal_year=2021, fiscal_period="Q2", value=2.0),
        ]
        out, suppressed = suppress_ambiguous_fiscal_periods(facts)
        self.assertEqual(suppressed, 0)
        self.assertEqual([f.fiscal_period for f in out], ["Q2", "Q2"])

    def test_same_label_in_different_period_types_is_not_ambiguous(self):
        # A duration Q2 and an instant Q2 describe the same quarter from two
        # statements; they are not competing claims.
        facts = [
            fact(start="2021-04-01", end="2021-06-30", fiscal_year=2021, fiscal_period="Q2", value=1.0),
            fact(start=None, end="2021-06-30", fiscal_year=2021, fiscal_period="Q2", value=2.0,
                 period_type="instant-Q"),
        ]
        _, suppressed = suppress_ambiguous_fiscal_periods(facts)
        self.assertEqual(suppressed, 0)

    def test_already_none_labels_are_left_alone(self):
        facts = [fact(start="2021-04-01", end="2021-06-30", fiscal_year=2021,
                      fiscal_period=None, value=1.0)]
        out, suppressed = suppress_ambiguous_fiscal_periods(facts)
        self.assertEqual(suppressed, 0)
        self.assertIsNone(out[0].fiscal_period)


class YoyCollisionTests(unittest.TestCase):
    """Defence in depth: even if an ambiguous label reaches this layer, the
    last fact must not silently win the index slot."""

    def test_colliding_key_produces_no_yoy_result_for_either_period(self):
        facts = [
            fact(start="2020-04-01", end="2020-06-30", fiscal_year=2020, fiscal_period="Q2", value=100.0),
            # Two 2021 periods both labelled Q2 -- the AT&T shape.
            fact(start="2021-04-01", end="2021-06-30", fiscal_year=2021, fiscal_period="Q2", value=110.0),
            fact(start="2021-07-01", end="2021-09-30", fiscal_year=2021, fiscal_period="Q2", value=90.0),
        ]
        results, skipped = compute_yoy_growth({"revenue": facts})
        # Neither 2021 period may produce growth off the ambiguous label, and
        # 2020 must not be matched forward into it either.
        self.assertEqual(results, [])
        reasons = {s.missing_input for s in skipped}
        self.assertIn("trustworthy_fiscal_period_label", reasons)

    def test_unambiguous_pairing_still_computes(self):
        facts = [
            fact(start="2020-04-01", end="2020-06-30", fiscal_year=2020, fiscal_period="Q2", value=100.0),
            fact(start="2021-04-01", end="2021-06-30", fiscal_year=2021, fiscal_period="Q2", value=110.0),
        ]
        results, _ = compute_yoy_growth({"revenue": facts})
        self.assertEqual(len(results), 1)
        self.assertAlmostEqual(results[0].value, 0.10)


class RealDataRegressionTests(unittest.TestCase):
    """The two collisions this fix was written for, plus a universe-wide
    invariant, on the actual filings."""

    @classmethod
    def setUpClass(cls):
        if not RAW_DIR.exists() or not any(RAW_DIR.glob("CIK*.json")):
            raise unittest.SkipTest("no raw SEC data in data/raw")
        cls.by_company = {
            path.stem: normalize_all(json.loads(path.read_text()))[0]
            for path in sorted(RAW_DIR.glob("CIK*.json"))
        }

    def test_att_fy2021_q2_collision_is_resolved(self):
        # SEC tagged 2021-07-01..2021-09-30 as "Q2" on a 10-Q filed
        # 2021-11-04. Both that period and the real Q2 must lose the label.
        revenue = self.by_company["CIK0000732717"]["revenue"]
        for end in ("2021-06-30", "2021-09-30"):
            match = [f for f in revenue if f.end == end and f.period_type == "Q"]
            self.assertEqual(len(match), 1, end)
            self.assertIsNone(match[0].fiscal_period, f"{end} kept an ambiguous label")
            self.assertEqual(match[0].fiscal_year, 2021)  # year is untouched
        # The values themselves survive -- this suppresses a label, not a fact.
        self.assertEqual(
            {f.end: f.value for f in revenue
             if f.period_type == "Q" and f.end in ("2021-06-30", "2021-09-30")},
            {"2021-06-30": 35_740_000_000.0, "2021-09-30": 31_326_000_000.0},
        )

    def test_nvidia_fy2010_q3_collision_is_resolved(self):
        # SEC tagged 2010-05-03..2010-08-01 as "Q3" when it is Q2, colliding
        # with the real Q3 ending 2010-10-31.
        revenue = self.by_company["CIK0001045810"]["revenue"]
        for end in ("2010-08-01", "2010-10-31"):
            match = [f for f in revenue if f.end == end and f.period_type == "Q"]
            self.assertEqual(len(match), 1, end)
            self.assertIsNone(match[0].fiscal_period, f"{end} kept an ambiguous label")
        self.assertEqual(
            {f.end: f.value for f in revenue
             if f.period_type == "Q" and f.end in ("2010-08-01", "2010-10-31")},
            {"2010-08-01": 811_208_000.0, "2010-10-31": 843_912_000.0},
        )

    def test_no_impossible_duplicate_labels_remain_anywhere(self):
        """A fiscal year has one Q1..Q4. After normalization, no
        (fiscal_year, period_type, fiscal_period) may cover two periods --
        across every metric of all 16 companies."""
        offenders = []
        for cik, by_metric in self.by_company.items():
            for metric, facts in by_metric.items():
                groups = collections.defaultdict(set)
                for f in facts:
                    if f.fiscal_period is None:
                        continue
                    groups[(f.fiscal_year, f.period_type, f.fiscal_period)].add((f.start, f.end))
                for key, periods in groups.items():
                    if len(periods) > 1:
                        offenders.append(f"{cik} {metric} {key}: {sorted(periods)}")
        self.assertEqual(offenders, [], "\n".join(offenders))

    def test_att_2022_q2_growth_is_no_longer_measured_against_september(self):
        """The bug in its original form: YoY for the quarter ending
        2022-06-30 was computed against 2021-09-30."""
        facts = self.by_company["CIK0000732717"]
        results, _ = compute_yoy_growth(facts, "revenue", "Revenue")
        wrong = [r for r in results if r.end == "2022-06-30"]
        for r in wrong:
            ends = {i.end for i in r.inputs}
            self.assertNotIn("2021-09-30", ends,
                             "still comparing against the mislabelled September quarter")

    def test_suppression_never_deletes_a_fact(self):
        """Only labels are suppressed. Fact counts must match what
        normalization produced before the suppression step."""
        for path in sorted(RAW_DIR.glob("CIK*.json")):
            raw = json.loads(path.read_text())
            fixed, report = normalize_all(raw, derive=False)
            for metric, facts in fixed.items():
                restored, _ = suppress_ambiguous_fiscal_periods(facts)
                self.assertEqual(len(restored), len(facts), f"{path.stem} {metric}")
            self.assertIn("ambiguous_fiscal_period_labels", report)
