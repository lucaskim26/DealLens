"""Milestone 15.10: historical price / share-count basis comparability.

Run with:
    python3 -m unittest discover -s tests

Market Cap = price x shares only means something when both sides share a
basis. Alpha Vantage prices are as-traded and discontinuous at a split; SEC
share counts are restated by later filings. The tests below pin the four
evidence tiers, and especially the two refusals -- an uncorroborated price
move, and a period that spans the event.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.basis import basis_adjustment, detect_basis_events, spans_event
from src.market_data import MarketPrice
from src.models import NormalizedFact

RAW = Path(__file__).parent.parent / "data" / "raw"
MARKET = Path(__file__).parent.parent / "data" / "market"


def prices(pairs) -> list[MarketPrice]:
    return [MarketPrice(date=d, close=c) for d, c in pairs]


def facts_with_split(ratio=7.0, end="2014-06-06", accn="accn-split") -> dict:
    return {"facts": {"us-gaap": {"StockholdersEquityNoteStockSplitConversionRatio1":
            {"units": {"pure": [{"end": end, "val": ratio, "accn": accn, "form": "10-Q",
                                 "filed": end, "fy": 2014, "fp": "Q3"}]}}}}}


def share_fact(*, start="2012-10-01", end="2012-12-31", value=6_617_483_000.0,
               filed="2014-10-27") -> NormalizedFact:
    return NormalizedFact(
        metric="diluted_shares_outstanding", label="Diluted Shares",
        statement="income_statement", concept="WeightedAverageNumberOfDilutedSharesOutstanding",
        unit="shares", period_type="Q", fiscal_year=2013, fiscal_period="Q1",
        start=start, end=end, value=value, form="10-Q", filed=filed,
        accession_number="accn-fact", filing_fiscal_year=2013, filing_fiscal_period="Q1",
        revision_type="none", original_value=None, original_form=None,
        original_filed=None, original_accession_number=None,
    )


class EventDetectionTests(unittest.TestCase):

    def test_sec_ratio_plus_price_jump_produces_an_event(self):
        ev = detect_basis_events(
            facts_with_split(),
            prices([("2014-06-06", 645.57), ("2014-06-13", 91.28)]),
        )
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0].date, "2014-06-13")   # the PRICE dates it
        self.assertEqual(ev[0].ratio, 7.0)           # SEC supplies the ratio
        self.assertAlmostEqual(ev[0].price_ratio, 7.07, places=1)

    def test_price_jump_without_sec_corroboration_is_not_an_event(self):
        # "A detectable discontinuity is evidence of a discontinuity, not
        # evidence of its cause." A halving may be a split or a crash.
        ev = detect_basis_events(
            {"facts": {"us-gaap": {}}},
            prices([("2014-06-06", 100.0), ("2014-06-13", 45.0)]),
        )
        self.assertEqual(ev, [])

    def test_sec_assertion_without_a_price_jump_is_not_an_event(self):
        # SEC's fact is dated by the asserting filing's period end, so it
        # cannot place the event in time on its own.
        ev = detect_basis_events(
            facts_with_split(),
            prices([("2014-06-06", 100.0), ("2014-06-13", 99.0)]),
        )
        self.assertEqual(ev, [])

    def test_ratio_must_match_the_measured_move(self):
        # A 7:1 assertion cannot explain a 2x price move.
        ev = detect_basis_events(
            facts_with_split(ratio=7.0),
            prices([("2014-06-06", 100.0), ("2014-06-13", 50.0)]),
        )
        self.assertEqual(ev, [])

    def test_reverse_split_fraction_is_normalised_to_forward_magnitude(self):
        ev = detect_basis_events(
            facts_with_split(ratio=0.5),
            prices([("2014-06-06", 100.0), ("2014-06-13", 50.0)]),
        )
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0].ratio, 2.0)


class AdjustmentTests(unittest.TestCase):

    def setUp(self):
        self.events = detect_basis_events(
            facts_with_split(), prices([("2014-06-06", 645.57), ("2014-06-13", 91.28)]))

    def test_fact_filed_after_the_event_is_transformed(self):
        # Priced before the split, as M15.10's period-end basis assumed.
        adj = basis_adjustment(share_fact(), self.events, "2013-01-25")
        self.assertIsNotNone(adj)
        self.assertEqual(adj.action, "stock_split")
        self.assertEqual(adj.adjustment_factor, 7.0)
        self.assertEqual(adj.reported_value, 6_617_483_000.0)
        self.assertAlmostEqual(adj.comparable_value, 945_354_714.29, places=1)
        self.assertFalse(adj.period_spans_event)
        # Provenance must name the event and both corroborating ratios.
        self.assertIn("7:1", adj.eligibility)
        self.assertIn("2014-06-13", adj.eligibility)
        self.assertEqual((adj.basis_from, adj.basis_to), ("2014-10-27", "2013-01-25"))

    def test_fact_filed_before_the_event_is_already_as_traded(self):
        self.assertIsNone(basis_adjustment(share_fact(filed="2013-01-24"), self.events, "2013-01-25"))

    def test_period_spanning_the_event_is_never_transformed(self):
        # The invariant: a weighted average over a period CONTAINING the
        # split already incorporates it. Dividing again is tidy and wrong.
        spanning = share_fact(start="2014-04-01", end="2014-06-30", filed="2015-01-28")
        self.assertIsNotNone(spans_event(spanning, self.events))
        self.assertIsNone(basis_adjustment(spanning, self.events, "2015-01-30"))

    def test_instant_facts_cannot_span(self):
        instant = share_fact(start=None, end="2014-06-30")
        self.assertIsNone(spans_event(instant, self.events))

    def test_no_events_means_no_adjustment(self):
        self.assertIsNone(basis_adjustment(share_fact(), [], "2013-01-25"))

    def test_the_reported_value_is_always_preserved(self):
        adj = basis_adjustment(share_fact(), self.events, "2013-01-25")
        self.assertEqual(adj.reported_value, share_fact().value)
        self.assertNotEqual(adj.comparable_value, adj.reported_value)


class RealDataTests(unittest.TestCase):
    """The 11 tier-A events, on the actual filings and price series."""

    CIK = {"AAPL": "CIK0000320193", "NKE": "CIK0000320187", "NVDA": "CIK0001045810",
           "SBUX": "CIK0000829224", "TSLA": "CIK0001318605", "WBD": "CIK0001437107",
           "CVNA": "CIK0001690820", "KO": "CIK0000021344", "BA": "CIK0000012927"}

    @classmethod
    def setUpClass(cls):
        if not RAW.exists() or not any(RAW.glob("CIK*.json")):
            raise unittest.SkipTest("no raw SEC data")
        cls.events = {}
        for t, cik in cls.CIK.items():
            cf = json.loads((RAW / f"{cik}.json").read_text())
            rows = json.loads((MARKET / f"{t}_prices.json").read_text())
            cls.events[t] = detect_basis_events(
                cf, [MarketPrice(date=r["date"], close=r["close"]) for r in rows])

    def test_the_validated_events_are_detected(self):
        expected = {
            "AAPL": [("2014-06-13", 7.0), ("2020-09-04", 4.0)],
            "NKE": [("2012-12-28", 2.0), ("2015-12-24", 2.0)],
            "NVDA": [("2021-07-23", 4.0), ("2024-06-14", 10.0)],
            "SBUX": [("2015-04-10", 2.0)],
            "TSLA": [("2020-09-04", 5.0), ("2022-08-26", 3.0)],
        }
        for t, want in expected.items():
            got = [(e.date, e.ratio) for e in self.events[t]]
            self.assertEqual(got, want, t)

    def test_uncorroborated_price_jumps_produce_no_events(self):
        # KO's 2012 2:1 shows a clean 1.99x price move but KO never tagged
        # the SEC split concept, so it must NOT drive a transformation.
        self.assertEqual(self.events["KO"], [])
        # BA has neither.
        self.assertEqual(self.events["BA"], [])

    def test_aapl_fy2012_reconstructs_onto_its_neighbours_basis(self):
        facts = json.loads(
            (Path(__file__).parent.parent / "data" / "normalized" / "AAPL_normalized.json").read_text())
        fy2012 = [f for f in facts["diluted_shares_outstanding"]
                  if f["period_type"] == "FY" and f["end"] == "2012-09-29"][0]
        fact = NormalizedFact(**{k: v for k, v in fy2012.items()
                                 if k not in ("derivation", "scale_correction")})
        # FY2012's P/B is priced at 2012-11-02, before the 2014 split.
        adj = basis_adjustment(fact, self.events["AAPL"], "2012-11-02")
        self.assertIsNotNone(adj)
        self.assertEqual(adj.adjustment_factor, 7.0)
        # Its neighbouring quarters sit at ~944.9M, filed before the split.
        self.assertAlmostEqual(adj.comparable_value / 1e6, 945.4, places=0)
