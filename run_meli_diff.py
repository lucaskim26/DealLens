#!/usr/bin/env python3
"""Milestone 15 entry point: generate "What Changed?" for a company.

Usage:
    python3 run_meli_diff.py [TICKER] [--refresh]

Reuses the raw SEC data cached by run_meli_ingestion.py and re-runs
normalization + calculation in-process (no new SEC request unless
--refresh or the cache is missing), the same pattern every other
run_meli_*.py script follows.

Compares the current period's Fundamentals Insights against the period
immediately before it, using the "time travel" mechanism in src/diff.py:
the same generate_insights/synthesize_take logic re-run against a dataset
with the most recent CalculatedMetric per (metric, period_type) removed,
never a second classifier. Fundamentals only in this first version --
Valuation transitions are structurally straightforward to add later (same
mechanism, ValuationInsight's level would need routing through
synthesis.py's cheap/rich direction table first) but are out of scope
here.

Writes to data/diff/, its own pipeline stage, parallel to (never feeding
into) data/take/, data/synthesis/, data/read/, and data/cross_context/.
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
from src.diff import generate_diff_all
from src.normalize import normalize_all
from src.sec_client import fetch_company_facts

ROOT = Path(__file__).parent

SECTION_TITLE = {"FY": "Most Recent Fiscal Year", "Q": "Most Recent Quarter"}
CHANGE_MARKER = {"upgrade": "[UP]", "downgrade": "[DOWN]", "unchanged": "[ = ]"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ticker", nargs="?", default="MELI", help="Ticker symbol (default: MELI)")
    parser.add_argument("--refresh", action="store_true", help="Force re-download of SEC data")
    return parser.parse_args()


def save_diff(results: dict, json_path: Path) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps({k: v.to_dict() for k, v in results.items()}, indent=2), newline="\n")


def print_report(entity: str, results: dict, json_path: Path) -> None:
    print(f"\nEntity: {entity}")
    print("=" * 72)

    for period_type in ("FY", "Q"):
        print(f"\n[{SECTION_TITLE[period_type]}]")
        diff = results.get(period_type)
        if diff is None:
            print("    no prior period available for comparison")
            continue

        print(f"    comparing {diff.current_end} vs {diff.previous_end}")
        print(f"    verdict score change: {diff.verdict_score_delta:+.2f}")
        if not diff.transitions:
            print("    no comparable topics")
            continue
        for t in diff.transitions:
            marker = CHANGE_MARKER.get(t.signal_change, "[?]")
            print(f"    {marker} {t.topic:<22s} {t.previous.signal:<9s} -> {t.current.signal:<9s} "
                  f"(delta {t.value_delta:+.4f})")
            print(f"          {t.friendly_explanation}")

    print("\n" + "=" * 72)
    print(f"Diff JSON: {json_path.relative_to(ROOT)}")


def main() -> None:
    args = parse_args()
    ticker = args.ticker.upper()
    cik = resolve_cik(ticker)

    raw_path = ROOT / "data" / "raw" / f"CIK{cik:010d}.json"
    diff_json_path = ROOT / "data" / "diff" / f"{ticker}_diff.json"

    company_facts = fetch_company_facts(cik, raw_path, force_refresh=args.refresh)
    entity = build_company_info(company_facts, ticker, cik).name

    facts_by_metric, _normalize_report = normalize_all(company_facts)
    results_, _skipped, _warnings = calculate_all(facts_by_metric)
    calculated_by_metric = defaultdict(list)
    for r in results_:
        calculated_by_metric[r.metric].append(r)

    results = generate_diff_all(calculated_by_metric)
    save_diff(results, diff_json_path)
    print_report(entity, results, diff_json_path)


if __name__ == "__main__":
    main()
