#!/usr/bin/env python3
"""Milestone 04 entry point: synthesize the DealLens Take for a company.

Usage:
    python3 run_meli_take.py [TICKER] [--refresh]

TICKER defaults to MELI (backward compatible with Milestones 01-05).
Must be present in src/companies.py's TICKER_TO_CIK registry.

Reuses the raw SEC data cached by run_meli_ingestion.py and re-runs
normalization + calculation + context generation in-process (no new SEC
request unless --refresh or the cache is missing). Writes the Take to
data/take/, the final layer in the pipeline:

    raw -> normalized -> calculated -> insights -> take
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
from src.take import synthesize_takes

ROOT = Path(__file__).parent

SECTION_TITLE = {"FY": "Most Recent Fiscal Year", "Q": "Most Recent Quarter"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ticker", nargs="?", default="MELI", help="Ticker symbol (default: MELI)")
    parser.add_argument("--refresh", action="store_true", help="Force re-download from SEC")
    return parser.parse_args()


def save_takes(takes: dict, json_path: Path) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps({k: v.to_dict() for k, v in takes.items()}, indent=2), newline="\n")


def save_gaps(skipped, json_path: Path) -> None:
    """Milestone 12.1: persists the structured reason behind each of
    DealLensTake.missing_dimensions -- see src.models.EvidenceGap."""
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps([s.to_evidence_gap().to_dict() for s in skipped], indent=2), newline="\n")


def _print_signal_list(title: str, signals) -> None:
    print(f"    {title}:")
    if not signals:
        print("      (none)")
        return
    for s in signals:
        print(f"      - [{s.topic}, weight {s.weight:g}] {s.headline}")


def print_report(entity: str, takes: dict, json_path: Path) -> None:
    print(f"\nEntity: {entity}")
    print("=" * 72)

    for period_type in ("FY", "Q"):
        print(f"\n[{SECTION_TITLE[period_type]}]")
        take = takes.get(period_type)
        if take is None:
            print("    no take available (no insights generated for this period)")
            continue

        period_desc = f"FY{take.fiscal_year}" if period_type == "FY" else f"Q ending {take.end}"
        print(f"    period: {period_desc}\n")

        _print_signal_list("Bull Case", take.bull_case)
        print()
        _print_signal_list("Bear Case", take.bear_case)
        print()
        _print_signal_list("Neutral Notes", take.neutral_notes)

        print(f"\n    Verdict: {take.verdict_label}  (score {take.verdict_score:+.2f})")
        print(f"    Basis:   {take.basis}")
        print(f"    Coverage: {take.dimensions_available}/{take.dimensions_expected} dimensions available")
        if take.missing_dimensions:
            print(f"    Missing:  {', '.join(take.missing_dimensions)}")

    print("\n" + "=" * 72)
    print(f"Take JSON: {json_path.relative_to(ROOT)}")


def main() -> None:
    args = parse_args()
    ticker = args.ticker.upper()
    cik = resolve_cik(ticker)

    raw_path = ROOT / "data" / "raw" / f"CIK{cik:010d}.json"
    take_json_path = ROOT / "data" / "take" / f"{ticker}_take.json"
    take_gaps_json_path = ROOT / "data" / "take" / f"{ticker}_take_gaps.json"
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
    takes = synthesize_takes(insights, skipped)
    save_takes(takes, take_json_path)
    save_gaps(skipped, take_gaps_json_path)
    print_report(normalize_report["entity"], takes, take_json_path)
    print(f"Take gaps JSON: {take_gaps_json_path.relative_to(ROOT)} ({len(skipped)} gaps)")


if __name__ == "__main__":
    main()
