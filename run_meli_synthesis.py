#!/usr/bin/env python3
"""Milestone 09A entry point: synthesize Business Quality x Valuation for
a company.

Usage:
    python3 run_meli_synthesis.py [TICKER] [--refresh]

Reuses the raw SEC data cached by run_meli_ingestion.py and re-runs
normalization + calculation + context generation in-process (no new SEC
request unless --refresh or the cache is missing). If
data/market/{TICKER}_prices.json exists (see fetch_market_data.py), also
computes the Valuation axis; if it doesn't, the Valuation axis is simply
unavailable for every period -- a legitimate, expected state (see
src/synthesis.py), not an error.

Pure downstream synthesis: this script does not change verdict_score,
verdict_label, or any valuation multiple. Writes to data/synthesis/, its
own pipeline stage, parallel to (never feeding into) data/take/ and
data/valuation/.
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
from src.market_data import load_parsed_prices
from src.normalize import normalize_all
from src.sec_client import fetch_company_facts
from src.synthesis import synthesize_all
from src.take import synthesize_takes
from src.valuation import calculate_all_valuation_metrics

ROOT = Path(__file__).parent

SECTION_TITLE = {"FY": "Most Recent Fiscal Year", "Q": "Most Recent Quarter"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ticker", nargs="?", default="MELI", help="Ticker symbol (default: MELI)")
    parser.add_argument("--refresh", action="store_true", help="Force re-download of SEC data (not market prices)")
    return parser.parse_args()


def save_synthesis(results: dict, json_path: Path) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps({k: v.to_dict() for k, v in results.items()}, indent=2), newline="\n")


def print_report(entity: str, results: dict, json_path: Path) -> None:
    print(f"\nEntity: {entity}")
    print("=" * 72)

    for period_type in ("FY", "Q"):
        print(f"\n[{SECTION_TITLE[period_type]}]")
        result = results.get(period_type)
        if result is None:
            print("    no synthesis available (neither Business Quality nor Valuation has evidence)")
            continue

        bq = result.business_quality
        if bq is None:
            print("    Business Quality: unavailable (no Fundamentals Take for this period)")
        else:
            print(
                f"    Business Quality: {bq.quality}  "
                f"(coverage {bq.dimensions_available}/{bq.dimensions_expected} dimensions)"
            )

        val = result.valuation
        if val is None:
            print("    Valuation:        unavailable (no valuation metrics for this period)")
        else:
            missing = f", missing {', '.join(val.missing_metrics)}" if val.missing_metrics else ""
            print(
                f"    Valuation:        {val.direction}  "
                f"(coverage {val.metrics_available}/{val.metrics_expected} metrics{missing})"
            )

        print(f"\n    Synthesis: {result.label}")

    print("\n" + "=" * 72)
    print(f"Synthesis JSON: {json_path.relative_to(ROOT)}")


def main() -> None:
    args = parse_args()
    ticker = args.ticker.upper()
    cik = resolve_cik(ticker)

    raw_path = ROOT / "data" / "raw" / f"CIK{cik:010d}.json"
    prices_path = ROOT / "data" / "market" / f"{ticker}_prices.json"
    synthesis_json_path = ROOT / "data" / "synthesis" / f"{ticker}_synthesis.json"

    company_facts = fetch_company_facts(cik, raw_path, force_refresh=args.refresh)
    entity = build_company_info(company_facts, ticker, cik).name

    facts_by_metric, _normalize_report = normalize_all(company_facts)
    fundamental_results, _skipped, _warnings = calculate_all(facts_by_metric)
    calculated_by_metric = defaultdict(list)
    for r in fundamental_results:
        calculated_by_metric[r.metric].append(r)

    insights, skipped = generate_insights(calculated_by_metric)
    takes = synthesize_takes(insights, skipped)

    if prices_path.exists():
        prices = load_parsed_prices(prices_path)
        valuation_results, _val_skipped = calculate_all_valuation_metrics(
            facts_by_metric, calculated_by_metric, prices
        )
        valuation_by_metric = defaultdict(list)
        for r in valuation_results:
            valuation_by_metric[r.metric].append(r)
        valuation_insights, _val_insight_skipped = generate_valuation_insights(valuation_by_metric)
    else:
        print(
            f"Note: {prices_path.relative_to(ROOT)} not found -- Valuation axis will be "
            f"unavailable for every period. Run fetch_market_data.py {ticker} and "
            f"run_meli_valuation.py {ticker} first for a full synthesis.",
            file=sys.stderr,
        )
        valuation_insights = []
        valuation_results = []

    # M16.2: the figures, not just the insights, so the Valuation reading
    # can disclose a flag carried by a metric it rests on.
    results = synthesize_all(takes, valuation_insights, valuation_results)
    save_synthesis(results, synthesis_json_path)
    print_report(entity, results, synthesis_json_path)


if __name__ == "__main__":
    main()
