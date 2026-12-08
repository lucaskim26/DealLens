#!/usr/bin/env python3
"""Milestone 03 entry point: generate rule-based Insights for a company.

Usage:
    python3 run_meli_context.py [TICKER] [--refresh]

TICKER defaults to MELI (backward compatible with Milestones 01-05).
Must be present in src/companies.py's TICKER_TO_CIK registry.

Reuses the raw SEC data cached by run_meli_ingestion.py and re-runs
normalization + calculation in-process (no new SEC request unless
--refresh or the cache is missing). Writes Insights to data/insights/,
kept separate from data/calculated/ for the same reason each prior layer
is kept separate: this is the most opinionated, narrative layer yet.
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
from src.context import generate_insights
from src.normalize import normalize_all
from src.sec_client import fetch_company_facts

ROOT = Path(__file__).parent

SIGNAL_MARKER = {
    "positive": "[+]",
    "negative": "[-]",
    "warning": "[!]",
    "neutral": "[ ]",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ticker", nargs="?", default="MELI", help="Ticker symbol (default: MELI)")
    parser.add_argument("--refresh", action="store_true", help="Force re-download from SEC")
    return parser.parse_args()


def save_insights(insights, json_path: Path) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps([i.to_dict() for i in insights], indent=2), newline="\n")


def save_gaps(skipped, json_path: Path) -> None:
    """Milestone 12.1: persists the structured, topic-level reason each
    rule couldn't produce an Insight -- see src.models.EvidenceGap."""
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps([s.to_evidence_gap().to_dict() for s in skipped], indent=2), newline="\n")


def print_report(entity: str, insights, skipped, json_path: Path) -> None:
    print(f"\nEntity: {entity}")
    print("=" * 72)

    by_period_type = defaultdict(list)
    for insight in insights:
        by_period_type[insight.period_type].append(insight)
    skipped_by_period_type = defaultdict(list)
    for skip in skipped:
        skipped_by_period_type[skip.period_type].append(skip)

    for period_type, section_title in (("FY", "Most Recent Fiscal Year"), ("Q", "Most Recent Quarter")):
        section_insights = by_period_type.get(period_type, [])
        print(f"\n[{section_title}]")
        if not section_insights:
            print("    no insights available (insufficient trailing history)")
        else:
            anchor = section_insights[0]
            period_desc = f"FY{anchor.fiscal_year}" if period_type == "FY" else f"Q ending {anchor.end}"
            print(f"    period: {period_desc}")
            for insight in section_insights:
                marker = SIGNAL_MARKER.get(insight.signal, "[?]")
                print(f"    {marker} {insight.topic:<20s} {insight.signal:<9s} {insight.headline}")
                print(f"          {insight.detail}")

        for skip in skipped_by_period_type.get(period_type, []):
            print(f"    [skip] {skip.topic:<20s} {skip.reason}")

    print("\n" + "=" * 72)
    print(f"Total insights generated: {len(insights)}")
    print(f"Total insights skipped:   {len(skipped)}")
    print(f"Insights JSON: {json_path.relative_to(ROOT)}")


def main() -> None:
    args = parse_args()
    ticker = args.ticker.upper()
    cik = resolve_cik(ticker)

    raw_path = ROOT / "data" / "raw" / f"CIK{cik:010d}.json"
    insights_json_path = ROOT / "data" / "insights" / f"{ticker}_insights.json"
    insights_gaps_json_path = ROOT / "data" / "insights" / f"{ticker}_insights_gaps.json"
    company_json_path = ROOT / "data" / "company" / f"{ticker}_company.json"

    company_facts = fetch_company_facts(cik, raw_path, force_refresh=args.refresh)

    company_json_path.parent.mkdir(parents=True, exist_ok=True)
    company_json_path.write_text(json.dumps(build_company_info(company_facts, ticker, cik).to_dict(), indent=2), newline="\n")

    facts_by_metric, normalize_report = normalize_all(company_facts)
    results, _skipped, _warnings = calculate_all(facts_by_metric)

    calculated_by_metric = defaultdict(list)
    for r in results:
        calculated_by_metric[r.metric].append(r)

    insights, skipped = generate_insights(calculated_by_metric)
    save_insights(insights, insights_json_path)
    save_gaps(skipped, insights_gaps_json_path)
    print_report(normalize_report["entity"], insights, skipped, insights_json_path)
    print(f"Insights gaps JSON: {insights_gaps_json_path.relative_to(ROOT)} ({len(skipped)} gaps)")


if __name__ == "__main__":
    main()
