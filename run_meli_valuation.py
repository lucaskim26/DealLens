#!/usr/bin/env python3
"""Milestone 08 entry point: compute and report the Valuation dimension
(P/E, Price-to-Book, FCF Yield) for a company.

Usage:
    python3 run_meli_valuation.py [TICKER] [--refresh]

Requires data/market/{TICKER}_prices.json to already exist --  run
    python3 fetch_market_data.py TICKER
first. TICKER defaults to MELI. Reuses the raw SEC data cached by
run_meli_ingestion.py and re-runs normalization + calculation in-process
(no new SEC request unless --refresh or the cache is missing; --refresh
here only affects the SEC fetch, not the market price cache -- re-run
fetch_market_data.py --refresh separately for that).

Valuation is deliberately NOT part of the Fundamentals Take (Milestone 08
design decision): it answers a different question -- "is the current price
reasonable relative to this company's own trading history" -- not "are the
fundamentals healthy." Writes to data/valuation/, its own pipeline stage,
parallel to (never feeding into) data/insights/ and data/take/.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.calculations import calculate_all
from src.companies import build_company_info, resolve_cik
from src.context import generate_valuation_insights
from src.market_data import load_parsed_prices
from src.normalize import normalize_all
from src.sec_client import fetch_company_facts
from src.valuation import calculate_all_valuation_metrics

ROOT = Path(__file__).parent

LEVEL_MARKER = {"high": "[^]", "fair": "[=]", "low": "[v]"}
METRIC_ORDER = ["pe_ratio", "price_to_book", "fcf_yield"]
SECTION_TITLE = {"FY": "Most Recent Fiscal Year", "Q": "Most Recent Quarter"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ticker", nargs="?", default="MELI", help="Ticker symbol (default: MELI)")
    parser.add_argument("--refresh", action="store_true", help="Force re-download of SEC data (not market prices)")
    return parser.parse_args()


def save_valuation(results, json_path: Path) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    by_metric = defaultdict(list)
    for r in results:
        by_metric[r.metric].append(r.to_dict())
    json_path.write_text(json.dumps(dict(by_metric), indent=2), newline="\n")


def save_valuation_insights(insights, json_path: Path) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps([i.to_dict() for i in insights], indent=2), newline="\n")


def save_gaps(period_level_skipped, topic_level_skipped, json_path: Path) -> None:
    """Milestone 12.1: persists both levels of structured valuation gap --
    kept as two separate lists in one file rather than merged, preserving
    the same period-level/topic-level distinction the rest of the pipeline
    keeps decoupled (see src.models.EvidenceGap's docstring). period_level
    is why one specific period's multiple couldn't be computed (e.g. "TTM
    EPS negative"); topic_level is why a whole period_type has no
    ValuationInsight at all (e.g. "found 2 of 12 required Q periods")."""
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps({
        "period_level": [s.to_evidence_gap().to_dict() for s in period_level_skipped],
        "topic_level": [s.to_evidence_gap().to_dict() for s in topic_level_skipped],
    }, indent=2), newline="\n")


def format_value(metric: str, value: float) -> str:
    return f"{value:.2f}x"


def print_metrics_report(results, skipped, prices_count: int) -> None:
    print(f"Cached weekly closes: {prices_count}")
    print("=" * 72)

    by_metric = defaultdict(list)
    for r in results:
        by_metric[r.metric].append(r)
    skips_by_metric = defaultdict(list)
    for s in skipped:
        skips_by_metric[s.metric].append(s)

    for metric_key in METRIC_ORDER:
        rows = sorted(by_metric.get(metric_key, []), key=lambda r: (r.end, r.period_type))
        skips = skips_by_metric.get(metric_key, [])
        label = rows[0].label if rows else metric_key

        print(f"\n[{label}]")
        if not rows:
            print("    no periods could be calculated")
        else:
            fy_rows = [r for r in rows if r.period_type == "FY"]
            q_rows = [r for r in rows if r.period_type == "Q"]
            print(f"    periods calculated: {len(rows)}  (FY={len(fy_rows)}, Q={len(q_rows)})")
            if fy_rows:
                latest = fy_rows[-1]
                print(f"    most recent FY ({latest.fiscal_year}): {format_value(metric_key, latest.value)}")
            if q_rows:
                latest = q_rows[-1]
                print(f"    most recent Q  (ending {latest.end}): {format_value(metric_key, latest.value)}")
        if skips:
            print(f"    skipped periods: {len(skips)}")
            for s in skips[:5]:
                print(f"      - {s.period_label}: {s.reason}")
            if len(skips) > 5:
                print(f"      ... and {len(skips) - 5} more")

    print("\n" + "=" * 72)
    print(f"Total valuation periods calculated: {len(results)}")
    print(f"Total valuation periods skipped:    {len(skipped)}")


def print_context_report(insights, skipped) -> None:
    print("\nValuation Context (relative to this company's own trailing history):")
    print("=" * 72)

    by_period_type = defaultdict(list)
    for insight in insights:
        by_period_type[insight.period_type].append(insight)
    skip_by_period_type = defaultdict(list)
    for s in skipped:
        skip_by_period_type[s.period_type].append(s)

    for period_type in ("FY", "Q"):
        section = by_period_type.get(period_type, [])
        print(f"\n[{SECTION_TITLE[period_type]}]")
        if not section:
            print("    no valuation context available (insufficient trailing history)")
        for insight in section:
            marker = LEVEL_MARKER.get(insight.level, "[?]")
            print(f"    {marker} {insight.topic:<22s} {insight.level:<6s} {insight.headline}")
            print(f"          {insight.detail}")
        for s in skip_by_period_type.get(period_type, []):
            print(f"    [skip] {s.topic:<22s} {s.reason}")

    print("\n" + "=" * 72)
    print(f"Total valuation insights generated: {len(insights)}")
    print(f"Total valuation insights skipped:   {len(skipped)}")


def main() -> None:
    args = parse_args()
    ticker = args.ticker.upper()
    cik = resolve_cik(ticker)

    raw_path = ROOT / "data" / "raw" / f"CIK{cik:010d}.json"
    prices_path = ROOT / "data" / "market" / f"{ticker}_prices.json"
    valuation_json_path = ROOT / "data" / "valuation" / f"{ticker}_valuation.json"
    valuation_insights_path = ROOT / "data" / "valuation" / f"{ticker}_valuation_insights.json"
    valuation_gaps_path = ROOT / "data" / "valuation" / f"{ticker}_valuation_gaps.json"

    if not prices_path.exists():
        print(f"Error: {prices_path.relative_to(ROOT)} not found.", file=sys.stderr)
        print(f"Run: python3 fetch_market_data.py {ticker}", file=sys.stderr)
        sys.exit(1)

    company_facts = fetch_company_facts(cik, raw_path, force_refresh=args.refresh)
    entity = build_company_info(company_facts, ticker, cik).name

    facts_by_metric, _normalize_report = normalize_all(company_facts)
    fundamental_results, _skipped, _warnings = calculate_all(facts_by_metric)
    calculated_by_metric = defaultdict(list)
    for r in fundamental_results:
        calculated_by_metric[r.metric].append(r)

    prices = load_parsed_prices(prices_path)

    results, skipped = calculate_all_valuation_metrics(facts_by_metric, calculated_by_metric, prices, company_facts)
    save_valuation(results, valuation_json_path)

    valuation_by_metric = defaultdict(list)
    for r in results:
        valuation_by_metric[r.metric].append(r)
    insights, skipped_insights = generate_valuation_insights(valuation_by_metric)
    save_valuation_insights(insights, valuation_insights_path)
    save_gaps(skipped, skipped_insights, valuation_gaps_path)

    print(f"\nEntity: {entity}")
    print_metrics_report(results, skipped, len(prices))
    print_context_report(insights, skipped_insights)
    print(f"\nValuation JSON:          {valuation_json_path.relative_to(ROOT)}")
    print(f"Valuation Insights JSON: {valuation_insights_path.relative_to(ROOT)}")
    print(f"Valuation Gaps JSON:     {valuation_gaps_path.relative_to(ROOT)} "
          f"({len(skipped)} period-level, {len(skipped_insights)} topic-level)")


if __name__ == "__main__":
    main()
