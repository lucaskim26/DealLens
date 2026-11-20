"""Tests for src/valuation.py, src/market_data.py, and context.py's
Valuation rules: filing-date price alignment, TTM aggregation, the
negative-EPS/negative-equity guards, and the "high/fair/low relative to own
history" classification.

Run with:
    python3 -m unittest discover -s tests
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.context import (
    ContextSkipReason,
    _classify_valuation_level,
    generate_valuation_insights,
    rule_fcf_yield_valuation,
    rule_pb_valuation,
    rule_pe_valuation,
)
from src.market_data import MarketPrice, find_price_on_or_after, parse_weekly_prices
from src.models import CalculatedMetric, NormalizedFact
from src.valuation import (
    calculate_all_valuation_metrics,
    compute_fcf_yield,
    compute_pe_ratio,
    compute_price_to_book,
)


def _fact(
    metric="diluted_eps",
    period_type="FY",
    fiscal_year=2024,
    fiscal_period="FY",
    start="2024-01-01",
    end="2024-12-31",
    value=1.0,
    filed="2025-02-15",
    **overrides,
) -> NormalizedFact:
    defaults = dict(
        metric=metric,
        label=metric,
        statement="income_statement",
        concept="TestConcept",
        unit="USD/shares",
        period_type=period_type,
        fiscal_year=fiscal_year,
        fiscal_period=fiscal_period,
        start=start,
        end=end,
        value=value,
        form="10-K" if period_type in ("FY", "instant-FY") else "10-Q",
        filed=filed,
        accession_number="A",
        filing_fiscal_year=fiscal_year,
        filing_fiscal_period=fiscal_period,
        revision_type="none",
        original_value=None,
        original_form=None,
        original_filed=None,
        original_accession_number=None,
    )
    defaults.update(overrides)
    return NormalizedFact(**defaults)


def _calc(metric, period_type, fiscal_year, end, value, label=None) -> CalculatedMetric:
    return CalculatedMetric(
        metric=metric,
        label=label or metric,
        period_type=period_type,
        fiscal_year=fiscal_year,
        end=end,
        value=value,
        unit="ratio",
        inputs=(),
    )


def _price(date, close) -> MarketPrice:
    return MarketPrice(date=date, close=close)


class FindPriceOnOrAfterTests(unittest.TestCase):

    def test_exact_date_match(self):
        prices = [_price("2024-01-02", 10.0), _price("2024-01-03", 11.0)]
        self.assertEqual(find_price_on_or_after(prices, "2024-01-02").close, 10.0)

    def test_weekend_gap_skips_to_next_trading_day(self):
        # Filing date falls on a Saturday (2024-01-06); no trading that day.
        prices = [_price("2024-01-05", 10.0), _price("2024-01-08", 12.0)]
        result = find_price_on_or_after(prices, "2024-01-06")
        self.assertEqual(result.date, "2024-01-08")

    def test_target_beyond_available_range_returns_none(self):
        prices = [_price("2024-01-02", 10.0)]
        self.assertIsNone(find_price_on_or_after(prices, "2024-06-01"))

    def test_target_before_available_range_returns_earliest(self):
        prices = [_price("2024-01-02", 10.0), _price("2024-01-03", 11.0)]
        result = find_price_on_or_after(prices, "2020-01-01")
        self.assertEqual(result.date, "2024-01-02")

    def test_empty_prices_returns_none(self):
        self.assertIsNone(find_price_on_or_after([], "2024-01-02"))


class ParseWeeklyPricesTests(unittest.TestCase):

    def test_parses_and_sorts_ascending(self):
        raw = {
            "Weekly Time Series": {
                "2024-01-05": {"4. close": "11.50"},
                "2023-12-29": {"4. close": "10.00"},
            }
        }
        prices = parse_weekly_prices(raw)
        self.assertEqual([p.date for p in prices], ["2023-12-29", "2024-01-05"])
        self.assertAlmostEqual(prices[0].close, 10.00)
        self.assertAlmostEqual(prices[1].close, 11.50)

    def test_missing_series_key_returns_empty(self):
        self.assertEqual(parse_weekly_prices({}), [])


class ComputePeRatioTests(unittest.TestCase):

    def test_fy_pe_uses_price_on_or_after_filing_date(self):
        facts = {
            "diluted_eps": [
                _fact(period_type="FY", fiscal_year=2024, end="2024-12-31", value=2.0, filed="2025-02-15"),
            ]
        }
        prices = [_price("2025-02-14", 90.0), _price("2025-02-17", 100.0)]
        results, skipped = compute_pe_ratio(facts, prices)

        self.assertEqual(len(results), 1)
        self.assertEqual(skipped, [])
        # 2025-02-15 is a Saturday -> next trading day is 2025-02-17 ($100)
        self.assertAlmostEqual(results[0].value, 100.0 / 2.0)
        self.assertEqual(results[0].period_type, "FY")

    def test_negative_eps_is_skipped_not_computed(self):
        facts = {
            "diluted_eps": [
                _fact(period_type="FY", fiscal_year=2024, end="2024-12-31", value=-1.5, filed="2025-02-15"),
            ]
        }
        results, skipped = compute_pe_ratio(facts, [_price("2025-02-17", 100.0)])

        self.assertEqual(results, [])
        self.assertEqual(len(skipped), 1)
        self.assertIn("negative", skipped[0].reason)

    def test_zero_eps_is_skipped_not_computed(self):
        facts = {
            "diluted_eps": [
                _fact(period_type="FY", fiscal_year=2024, end="2024-12-31", value=0.0, filed="2025-02-15"),
            ]
        }
        results, skipped = compute_pe_ratio(facts, [_price("2025-02-17", 100.0)])

        self.assertEqual(results, [])
        self.assertIn("zero", skipped[0].reason)

    def test_q_track_sums_trailing_four_quarters_not_a_single_quarter(self):
        # Milestone 16.2 gave these quarters their real bounds. They
        # previously all carried _fact's default start of 2024-01-01, which
        # made the fixture four quarters that all begin on the same day --
        # something no filer reports, and which only passed because the
        # window was taken by POSITION without checking consecutiveness.
        facts = {
            "diluted_eps": [
                _fact(period_type="Q", fiscal_period="Q1", fiscal_year=2024, start="2024-01-01", end="2024-03-31", value=0.5, filed="2024-05-01"),
                _fact(period_type="Q", fiscal_period="Q2", fiscal_year=2024, start="2024-04-01", end="2024-06-30", value=0.6, filed="2024-08-01"),
                _fact(period_type="Q", fiscal_period="Q3", fiscal_year=2024, start="2024-07-01", end="2024-09-30", value=0.4, filed="2024-11-01"),
                _fact(period_type="Q", fiscal_period="Q4", fiscal_year=2024, start="2024-10-01", end="2024-12-31", value=0.5, filed="2025-02-15"),
            ]
        }
        prices = [_price("2025-02-17", 100.0)]
        results, skipped = compute_pe_ratio(facts, prices)

        self.assertEqual(len(results), 1)
        # TTM EPS = 0.5+0.6+0.4+0.5 = 2.0 -> P/E = 100/2.0 = 50, using the
        # 4th (anchor) quarter's own filing date, NOT its single-quarter EPS.
        self.assertAlmostEqual(results[0].value, 50.0)
        self.assertEqual(results[0].period_type, "Q")
        self.assertEqual(results[0].end, "2024-12-31")
        # The three earlier quarters cannot anchor a twelve-month window --
        # there is not enough history behind them -- and each says so.
        self.assertEqual(
            [s.end for s in skipped], ["2024-03-31", "2024-06-30", "2024-09-30"],
        )

    def test_fewer_than_four_quarters_records_why_rather_than_going_silent(self):
        # Milestone 16.2 changed this expectation deliberately. Two quarters
        # cannot form a trailing-twelve-month window, which was true before;
        # what was wrong is that the period produced NOTHING AT ALL -- no
        # value and no EvidenceGap -- so the evidence-quality badge could
        # only say the period was missing, never why. The engine's own rule
        # is that an abstention is a statement.
        facts = {
            "diluted_eps": [
                _fact(period_type="Q", fiscal_period="Q1", fiscal_year=2024, start="2024-01-01", end="2024-03-31", value=0.5, filed="2024-05-01"),
                _fact(period_type="Q", fiscal_period="Q2", fiscal_year=2024, start="2024-04-01", end="2024-06-30", value=0.6, filed="2024-08-01"),
            ]
        }
        results, skipped = compute_pe_ratio(facts, [_price("2024-08-02", 100.0)])
        self.assertEqual(results, [])
        self.assertEqual(len(skipped), 2)
        self.assertEqual(
            [s.condition for s in skipped],
            ["ttm_window_no_contiguous_predecessor"] * 2,
        )
        self.assertIn("found 2 of 4 consecutive periods", skipped[1].reason)

    def test_no_cached_price_covering_filing_date_is_skipped(self):
        facts = {
            "diluted_eps": [
                _fact(period_type="FY", fiscal_year=2024, end="2024-12-31", value=2.0, filed="2025-02-15"),
            ]
        }
        # Price cache only goes up to 2025-01-01 -- doesn't cover the filing.
        results, skipped = compute_pe_ratio(facts, [_price("2025-01-01", 90.0)])

        self.assertEqual(results, [])
        self.assertEqual(len(skipped), 1)
        self.assertIn("no cached market price", skipped[0].reason)


class ComputePriceToBookTests(unittest.TestCase):

    def test_normal_case(self):
        facts = {
            "shareholders_equity": [
                _fact(metric="shareholders_equity", period_type="instant-FY", fiscal_period="FY",
                      fiscal_year=2024, start=None, end="2024-12-31", value=1_000_000.0, filed="2025-02-15"),
            ],
            "diluted_shares_outstanding": [
                _fact(metric="diluted_shares_outstanding", period_type="FY", fiscal_period="FY",
                      fiscal_year=2024, end="2024-12-31", value=100_000.0, filed="2025-02-15"),
            ],
        }
        results, skipped = compute_price_to_book(facts, [_price("2025-02-17", 20.0)])

        self.assertEqual(len(results), 1)
        self.assertEqual(skipped, [])
        # market cap = 20.0 * 100,000 = 2,000,000; P/B = 2,000,000 / 1,000,000 = 2.0
        self.assertAlmostEqual(results[0].value, 2.0)
        self.assertEqual(results[0].period_type, "FY")  # normalized, not "instant-FY"

    def test_negative_equity_is_skipped_not_computed(self):
        facts = {
            "shareholders_equity": [
                _fact(metric="shareholders_equity", period_type="instant-FY", fiscal_period="FY",
                      fiscal_year=2024, start=None, end="2024-12-31", value=-500_000.0, filed="2025-02-15"),
            ],
            "diluted_shares_outstanding": [
                _fact(metric="diluted_shares_outstanding", period_type="FY", fiscal_period="FY",
                      fiscal_year=2024, end="2024-12-31", value=100_000.0, filed="2025-02-15"),
            ],
        }
        results, skipped = compute_price_to_book(facts, [_price("2025-02-17", 20.0)])

        self.assertEqual(results, [])
        self.assertEqual(len(skipped), 1)
        self.assertIn("negative", skipped[0].reason)

    def test_zero_equity_is_skipped_not_computed(self):
        facts = {
            "shareholders_equity": [
                _fact(metric="shareholders_equity", period_type="instant-FY", fiscal_period="FY",
                      fiscal_year=2024, start=None, end="2024-12-31", value=0.0, filed="2025-02-15"),
            ],
            "diluted_shares_outstanding": [
                _fact(metric="diluted_shares_outstanding", period_type="FY", fiscal_period="FY",
                      fiscal_year=2024, end="2024-12-31", value=100_000.0, filed="2025-02-15"),
            ],
        }
        results, skipped = compute_price_to_book(facts, [_price("2025-02-17", 20.0)])
        self.assertEqual(results, [])
        self.assertIn("zero", skipped[0].reason)

    def test_missing_shares_outstanding_is_skipped(self):
        facts = {
            "shareholders_equity": [
                _fact(metric="shareholders_equity", period_type="instant-FY", fiscal_period="FY",
                      fiscal_year=2024, start=None, end="2024-12-31", value=1_000_000.0, filed="2025-02-15"),
            ],
            "diluted_shares_outstanding": [],
        }
        results, skipped = compute_price_to_book(facts, [_price("2025-02-17", 20.0)])
        self.assertEqual(results, [])
        self.assertIn("no matching diluted_shares_outstanding", skipped[0].reason)

    def test_matches_shares_by_fiscal_period_not_exact_end_date(self):
        # Equity is an instant fact at a quarter-end; shares outstanding is
        # a duration/weighted-average fact whose own `end` need not be
        # identical -- both share (fiscal_year, fiscal_period) though.
        facts = {
            "shareholders_equity": [
                _fact(metric="shareholders_equity", period_type="instant-Q", fiscal_period="Q2",
                      fiscal_year=2024, start=None, end="2024-06-30", value=500_000.0, filed="2024-08-05"),
            ],
            "diluted_shares_outstanding": [
                _fact(metric="diluted_shares_outstanding", period_type="Q", fiscal_period="Q2",
                      fiscal_year=2024, end="2024-06-29", value=50_000.0, filed="2024-08-05"),
            ],
        }
        results, skipped = compute_price_to_book(facts, [_price("2024-08-06", 15.0)])

        self.assertEqual(len(results), 1)
        self.assertEqual(skipped, [])
        self.assertAlmostEqual(results[0].value, (15.0 * 50_000.0) / 500_000.0)
        self.assertEqual(results[0].period_type, "Q")


class ComputeFcfYieldTests(unittest.TestCase):

    def test_normal_case_positive_fcf(self):
        facts = {
            "cash_flow_from_operations": [
                _fact(metric="cash_flow_from_operations", period_type="FY", fiscal_period="FY",
                      fiscal_year=2024, end="2024-12-31", value=800_000.0, filed="2025-02-15"),
            ],
            "diluted_shares_outstanding": [
                _fact(metric="diluted_shares_outstanding", period_type="FY", fiscal_period="FY",
                      fiscal_year=2024, end="2024-12-31", value=100_000.0, filed="2025-02-15"),
            ],
        }
        calculated = {
            "free_cash_flow": [
                _calc("free_cash_flow", "FY", 2024, "2024-12-31", 500_000.0),
            ]
        }
        results, skipped = compute_fcf_yield(facts, calculated, [_price("2025-02-17", 25.0)])

        self.assertEqual(len(results), 1)
        self.assertEqual(skipped, [])
        # market cap = 25 * 100,000 = 2,500,000; yield = 500,000 / 2,500,000 = 0.2
        self.assertAlmostEqual(results[0].value, 0.2)

    def test_negative_fcf_is_not_skipped_unlike_pe(self):
        # Explicit design decision: FCF Yield has no sign guard on FCF --
        # a negative yield is a meaningful, interpretable number (burning
        # cash relative to market cap), unlike P/E's undefined-for-negative
        # case.
        facts = {
            "cash_flow_from_operations": [
                _fact(metric="cash_flow_from_operations", period_type="FY", fiscal_period="FY",
                      fiscal_year=2024, end="2024-12-31", value=-200_000.0, filed="2025-02-15"),
            ],
            "diluted_shares_outstanding": [
                _fact(metric="diluted_shares_outstanding", period_type="FY", fiscal_period="FY",
                      fiscal_year=2024, end="2024-12-31", value=100_000.0, filed="2025-02-15"),
            ],
        }
        calculated = {
            "free_cash_flow": [
                _calc("free_cash_flow", "FY", 2024, "2024-12-31", -300_000.0),
            ]
        }
        results, skipped = compute_fcf_yield(facts, calculated, [_price("2025-02-17", 25.0)])

        self.assertEqual(len(results), 1)
        self.assertEqual(skipped, [])
        self.assertAlmostEqual(results[0].value, -300_000.0 / (25.0 * 100_000.0))

    def test_q_track_sums_trailing_four_quarters(self):
        facts = {
            "cash_flow_from_operations": [
                # Each quarter needs its OWN start: `_fact` defaults every
                # fact to start="2024-01-01", which would make these four
                # cumulative year-to-date periods rather than four
                # consecutive quarters -- not a trailing twelve months at
                # all. The positional window never noticed; ttm.py does.
                _fact(metric="cash_flow_from_operations", period_type="Q", fiscal_period="Q1",
                      fiscal_year=2024, start="2024-01-01", end="2024-03-31", value=100.0,
                      filed="2024-05-01"),
                _fact(metric="cash_flow_from_operations", period_type="Q", fiscal_period="Q2",
                      fiscal_year=2024, start="2024-04-01", end="2024-06-30", value=100.0,
                      filed="2024-08-01"),
                _fact(metric="cash_flow_from_operations", period_type="Q", fiscal_period="Q3",
                      fiscal_year=2024, start="2024-07-01", end="2024-09-30", value=100.0,
                      filed="2024-11-01"),
                _fact(metric="cash_flow_from_operations", period_type="Q", fiscal_period="Q4",
                      fiscal_year=2024, start="2024-10-01", end="2024-12-31", value=100.0,
                      filed="2025-02-15"),
            ],
            "diluted_shares_outstanding": [
                _fact(metric="diluted_shares_outstanding", period_type="Q", fiscal_period="Q4",
                      fiscal_year=2024, end="2024-12-31", value=1_000.0, filed="2025-02-15"),
            ],
        }
        calculated = {
            "free_cash_flow": [
                _calc("free_cash_flow", "Q", 2024, "2024-03-31", 50.0),
                _calc("free_cash_flow", "Q", 2024, "2024-06-30", 50.0),
                _calc("free_cash_flow", "Q", 2024, "2024-09-30", 50.0),
                _calc("free_cash_flow", "Q", 2024, "2024-12-31", 50.0),
            ]
        }
        results, skipped = compute_fcf_yield(facts, calculated, [_price("2025-02-17", 10.0)])

        self.assertEqual(len(results), 1)
        self.assertEqual(skipped, [])
        # TTM FCF = 50*4 = 200; market cap = 10 * 1000 = 10,000; yield = 0.02
        self.assertAlmostEqual(results[0].value, 200.0 / 10_000.0)

    def test_missing_cfo_fact_is_skipped(self):
        calculated = {"free_cash_flow": [_calc("free_cash_flow", "FY", 2024, "2024-12-31", 500_000.0)]}
        results, skipped = compute_fcf_yield({}, calculated, [_price("2025-02-17", 25.0)])
        self.assertEqual(results, [])
        self.assertEqual(len(skipped), 1)
        self.assertIn("cash_flow_from_operations", skipped[0].reason)


class ClassifyValuationLevelTests(unittest.TestCase):

    def test_within_band_is_fair(self):
        self.assertEqual(_classify_valuation_level(21.0, 20.0), "fair")  # +5%
        self.assertEqual(_classify_valuation_level(19.0, 20.0), "fair")  # -5%

    def test_above_band_is_high(self):
        self.assertEqual(_classify_valuation_level(25.0, 20.0), "high")  # +25%

    def test_below_band_is_low(self):
        self.assertEqual(_classify_valuation_level(15.0, 20.0), "low")  # -25%

    def test_exactly_at_band_boundary_is_still_fair(self):
        # deviation of exactly 0.15 is not > 0.15
        self.assertEqual(_classify_valuation_level(23.0, 20.0), "fair")

    def test_zero_median_defensively_returns_fair(self):
        self.assertEqual(_classify_valuation_level(5.0, 0.0), "fair")


class ValuationContextRuleTests(unittest.TestCase):

    def test_pe_high_relative_to_own_history(self):
        # 12 trailing quarters, latest well above the group's median.
        calculated = {
            "pe_ratio": [
                _calc("pe_ratio", "Q", 2022, f"2022-{m:02d}-28", 20.0, label="P/E Ratio")
                for m in (3, 6, 9, 12)
            ] + [
                _calc("pe_ratio", "Q", 2023, f"2023-{m:02d}-28", 20.0, label="P/E Ratio")
                for m in (3, 6, 9, 12)
            ] + [
                _calc("pe_ratio", "Q", 2024, "2024-03-28", 20.0, label="P/E Ratio"),
                _calc("pe_ratio", "Q", 2024, "2024-06-28", 20.0, label="P/E Ratio"),
                _calc("pe_ratio", "Q", 2024, "2024-09-28", 20.0, label="P/E Ratio"),
                _calc("pe_ratio", "Q", 2024, "2024-12-28", 40.0, label="P/E Ratio"),  # latest, elevated
            ]
        }
        insight, skip = rule_pe_valuation(calculated, "Q")

        self.assertIsNone(skip)
        self.assertEqual(insight.topic, "pe_valuation")
        self.assertEqual(insight.level, "high")
        self.assertIn("elevado", insight.headline.lower())

    def test_pb_fair_relative_to_own_history(self):
        calculated = {
            "price_to_book": [
                _calc("price_to_book", "FY", 2022, "2022-12-31", 3.0, label="Price-to-Book"),
                _calc("price_to_book", "FY", 2023, "2023-12-31", 3.1, label="Price-to-Book"),
                _calc("price_to_book", "FY", 2024, "2024-12-31", 2.9, label="Price-to-Book"),
            ]
        }
        insight, skip = rule_pb_valuation(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.level, "fair")
        self.assertIn("en línea", insight.headline.lower())

    def test_fcf_yield_headline_notes_inverted_interpretation(self):
        calculated = {
            "fcf_yield": [
                _calc("fcf_yield", "FY", 2022, "2022-12-31", 0.03, label="FCF Yield"),
                _calc("fcf_yield", "FY", 2023, "2023-12-31", 0.03, label="FCF Yield"),
                _calc("fcf_yield", "FY", 2024, "2024-12-31", 0.08, label="FCF Yield"),  # elevated yield
            ]
        }
        insight, skip = rule_fcf_yield_valuation(calculated, "FY")

        self.assertIsNone(skip)
        self.assertEqual(insight.level, "high")
        # The level is mechanically "high" (the number itself is elevated),
        # but the detail text must clarify this reads as CHEAPER, not
        # richer, unlike a high P/E or Price-to-Book.
        self.assertIn("precio relativo", insight.detail.lower())

    def test_insufficient_history_produces_explicit_skip_not_none(self):
        calculated = {
            "pe_ratio": [
                _calc("pe_ratio", "FY", 2023, "2023-12-31", 20.0, label="P/E Ratio"),
                _calc("pe_ratio", "FY", 2024, "2024-12-31", 22.0, label="P/E Ratio"),
            ]
        }
        insight, skip = rule_pe_valuation(calculated, "FY")

        self.assertIsNone(insight)
        self.assertIsInstance(skip, ContextSkipReason)
        self.assertEqual(skip.topic, "pe_valuation")
        self.assertEqual(skip.period_type, "FY")
        self.assertIn("se encontraron 2 de los 3", skip.reason)


class GenerateValuationInsightsTests(unittest.TestCase):

    def test_returns_insights_and_skipped_tuple(self):
        calculated = {
            "pe_ratio": [
                _calc("pe_ratio", "FY", 2022, "2022-12-31", 20.0, label="P/E Ratio"),
                _calc("pe_ratio", "FY", 2023, "2023-12-31", 21.0, label="P/E Ratio"),
                _calc("pe_ratio", "FY", 2024, "2024-12-31", 22.0, label="P/E Ratio"),
            ]
        }
        insights, skipped = generate_valuation_insights(calculated)

        pe_insights = [i for i in insights if i.topic == "pe_valuation" and i.period_type == "FY"]
        self.assertEqual(len(pe_insights), 1)
        # price_to_book and fcf_yield entirely absent -- must produce skips,
        # not silently vanish (same discipline as Step 2's ContextSkipReason).
        self.assertTrue(any(s.topic == "pb_valuation" for s in skipped))
        self.assertTrue(any(s.topic == "fcf_yield_valuation" for s in skipped))

    def test_calculate_all_valuation_metrics_combines_all_three(self):
        facts = {
            "diluted_eps": [_fact(period_type="FY", fiscal_year=2024, end="2024-12-31", value=2.0, filed="2025-02-15")],
            "shareholders_equity": [
                _fact(metric="shareholders_equity", period_type="instant-FY", fiscal_period="FY",
                      fiscal_year=2024, start=None, end="2024-12-31", value=1_000_000.0, filed="2025-02-15"),
            ],
            "diluted_shares_outstanding": [
                _fact(metric="diluted_shares_outstanding", period_type="FY", fiscal_period="FY",
                      fiscal_year=2024, end="2024-12-31", value=100_000.0, filed="2025-02-15"),
            ],
            "cash_flow_from_operations": [
                _fact(metric="cash_flow_from_operations", period_type="FY", fiscal_period="FY",
                      fiscal_year=2024, end="2024-12-31", value=800_000.0, filed="2025-02-15"),
            ],
        }
        calculated = {"free_cash_flow": [_calc("free_cash_flow", "FY", 2024, "2024-12-31", 500_000.0)]}
        prices = [_price("2025-02-17", 20.0)]

        results, skipped = calculate_all_valuation_metrics(facts, calculated, prices)

        metrics_present = {r.metric for r in results}
        self.assertEqual(metrics_present, {"pe_ratio", "price_to_book", "fcf_yield"})


if __name__ == "__main__":
    unittest.main()
