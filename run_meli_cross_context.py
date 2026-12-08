#!/usr/bin/env python3
"""Milestone 13 entry point: generate Cross-Metric Context for a company.

Usage:
    python3 run_meli_cross_context.py [TICKER] [--refresh]

Reuses the raw SEC data cached by run_meli_ingestion.py and re-runs
normalization + calculation + context generation in-process (no new SEC
request unless --refresh or the cache is missing), the same pattern every
other run_meli_*.py script follows. If data/market/{TICKER}_prices.json
exists, also computes Valuation so the leverage_vs_valuation rule can
fire; if it doesn't, that one rule simply never fires for this company --
not an error (see src/cross_context.py).

Cross-Metric Context detects observable relationships BETWEEN existing
Fundamentals/Valuation signals -- it never recomputes verdict_score,
Business Quality, Valuation, or Synthesis, and is not consumed by
DealLens Read (two different questions: Read asks "how much evidence
backs this," Cross-Metric Context asks "what do these signals say
together"). Writes to data/cross_context/, its own pipeline stage,
parallel to (never feeding into) data/take/, data/valuation/,
data/synthesis/, and data/read/.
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
from src.context import generate_insights, generate_valuation_insights
from src.cross_context import generate_cross_metric_insights
from src.market_data import load_parsed_prices
from src.normalize import normalize_all
from src.sec_client import fetch_company_facts
from src.valuation import calculate_all_valuation_metrics

ROOT = Path(__file__).parent

SECTION_TITLE = {"FY": "Most Recent Fiscal Year", "Q": "Most Recent Quarter"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ticker", nargs="?", default="MELI", help="Ticker symbol (default: MELI)")
    parser.add_argument("--refresh", action="store_true", help="Force re-download of SEC data (not market prices)")
    return parser.parse_args()


def save_cross_context(results: dict, json_path: Path) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(
        {period_type: [insight.to_dict() for insight in items] for period_type, items in results.items()},
        indent=2,
    ), newline="\n")


def _signal_of(item) -> str:
    return getattr(item, "signal", None) or getattr(item, "level", "?")


def print_report(entity: str, results: dict, json_path: Path) -> None:
    print(f"\nEntity: {entity}")
    print("=" * 72)

    for period_type in ("FY", "Q"):
        print(f"\n[{SECTION_TITLE[period_type]}]")
        items = results.get(period_type, [])
        if not items:
            print("    no cross-metric relationships detected")
            continue
        for insight in items:
            print(f"    [{insight.kind}] {insight.relationship}")
            print(f"        {insight.headline}")
            print(f"        primary:   {insight.primary.topic} = {_signal_of(insight.primary)} "
                  f"({insight.primary.headline})")
            print(f"        secondary: {insight.secondary.topic} = {_signal_of(insight.secondary)} "
                  f"({insight.secondary.headline})")

    print("\n" + "=" * 72)
    total = sum(len(v) for v in results.values())
    print(f"Total cross-metric relationships detected: {total}")
    print(f"Cross-Metric Context JSON: {json_path.relative_to(ROOT)}")


def main() -> None:
    args = parse_args()
    ticker = args.ticker.upper()
    cik = resolve_cik(ticker)

    raw_path = ROOT / "data" / "raw" / f"CIK{cik:010d}.json"
    prices_path = ROOT / "data" / "market" / f"{ticker}_prices.json"
    cross_context_json_path = ROOT / "data" / "cross_context" / f"{ticker}_cross_context.json"

    company_facts = fetch_company_facts(cik, raw_path, force_refresh=args.refresh)
    entity = build_company_info(company_facts, ticker, cik).name

    facts_by_metric, _normalize_report = normalize_all(company_facts)
    fundamental_results, _skipped, _warnings = calculate_all(facts_by_metric)
    calculated_by_metric = defaultdict(list)
    for r in fundamental_results:
        calculated_by_metric[r.metric].append(r)

    insights, _insights_skipped = generate_insights(calculated_by_metric)

    if prices_path.exists():
        prices = load_parsed_prices(prices_path)
        valuation_results, _valuation_skipped = calculate_all_valuation_metrics(
            facts_by_metric, calculated_by_metric, prices
        )
        valuation_by_metric = defaultdict(list)
        for r in valuation_results:
            valuation_by_metric[r.metric].append(r)
        valuation_insights, _valuation_insights_skipped = generate_valuation_insights(valuation_by_metric)
    else:
        print(
            f"Note: {prices_path.relative_to(ROOT)} not found -- the leverage_vs_valuation rule "
            f"will never fire for this company. Run fetch_market_data.py {ticker} and "
            f"run_meli_valuation.py {ticker} first for full coverage.",
            file=sys.stderr,
        )
        valuation_insights = []

    results = generate_cross_metric_insights(insights, valuation_insights)
    save_cross_context(results, cross_context_json_path)
    print_report(entity, results, cross_context_json_path)


if __name__ == "__main__":
    main()
