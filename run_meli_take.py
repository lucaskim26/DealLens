#!/usr/bin/env python3
"""Milestone 04 entry point: synthesize the DealLens Take for MELI.

Usage:
    python3 run_meli_take.py [--refresh]

Reuses the raw SEC data cached by run_meli_ingestion.py and re-runs
normalization + calculation + context generation in-process (no new SEC
request unless --refresh or the cache is missing). Writes the Take to
data/take/, the final layer in the pipeline:

    raw -> normalized -> calculated -> insights -> take
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.calculations import calculate_all
from src.context import generate_insights
from src.normalize import normalize_all
from src.sec_client import fetch_company_facts
from src.take import synthesize_takes

MELI_CIK = 1099590
MELI_TICKER = "MELI"

ROOT = Path(__file__).parent
RAW_PATH = ROOT / "data" / "raw" / f"CIK{MELI_CIK:010d}.json"
TAKE_JSON_PATH = ROOT / "data" / "take" / f"{MELI_TICKER}_take.json"

SECTION_TITLE = {"FY": "Most Recent Fiscal Year", "Q": "Most Recent Quarter"}


def save_takes(takes: dict) -> None:
    TAKE_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    TAKE_JSON_PATH.write_text(json.dumps({k: v.to_dict() for k, v in takes.items()}, indent=2))


def _print_signal_list(title: str, signals) -> None:
    print(f"    {title}:")
    if not signals:
        print("      (none)")
        return
    for s in signals:
        print(f"      - [{s.topic}, weight {s.weight:g}] {s.headline}")


def print_report(entity: str, takes: dict) -> None:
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

    print("\n" + "=" * 72)
    print(f"Take JSON: {TAKE_JSON_PATH.relative_to(ROOT)}")


def main() -> None:
    force_refresh = "--refresh" in sys.argv

    company_facts = fetch_company_facts(MELI_CIK, RAW_PATH, force_refresh=force_refresh)
    facts_by_metric, normalize_report = normalize_all(company_facts)
    results, _skipped, _warnings = calculate_all(facts_by_metric)

    calculated_by_metric = defaultdict(list)
    for r in results:
        calculated_by_metric[r.metric].append(r)

    insights = generate_insights(calculated_by_metric)
    takes = synthesize_takes(insights)
    save_takes(takes)
    print_report(normalize_report["entity"], takes)


if __name__ == "__main__":
    main()
