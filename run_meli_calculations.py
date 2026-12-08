#!/usr/bin/env python3
"""Milestone 02 entry point: derive margins, YoY growth, and FCF for a company.

Usage:
    python3 run_meli_calculations.py [TICKER] [--refresh]

TICKER defaults to MELI (backward compatible with Milestones 01-05).
Must be present in src/companies.py's TICKER_TO_CIK registry.

Reuses the raw SEC data cached by run_meli_ingestion.py (data/raw/) and
re-runs normalization in-process -- no new SEC request unless --refresh or
the cache is missing. Writes derived metrics to data/calculated/, kept
separate from data/normalized/ since these are an opinionated derived
layer, not a faithful transcription of SEC data.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.calculations import calculate_all
from src.companies import build_company_info, resolve_cik
from src.normalize import normalize_all
from src.sec_client import fetch_company_facts

ROOT = Path(__file__).parent

CSV_FIELDS = [
    "metric", "label", "period_type", "fiscal_year", "end", "value", "unit",
    "inputs", "provenance_flags",
]

METRIC_ORDER = [
    "gross_margin", "operating_margin", "net_income_margin",
    "revenue_yoy_growth", "free_cash_flow",
    "current_ratio", "leverage_ratio",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ticker", nargs="?", default="MELI", help="Ticker symbol (default: MELI)")
    parser.add_argument("--refresh", action="store_true", help="Force re-download from SEC")
    return parser.parse_args()


def save_gaps(skipped, json_path: Path) -> None:
    """Milestone 12.1: persists the structured reason each skipped period
    couldn't be calculated -- previously computed but only ever printed
    (see print_report) and then discarded. See src.models.EvidenceGap."""
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps([s.to_evidence_gap().to_dict() for s in skipped], indent=2), newline="\n")


def save_calculated(results, json_path: Path, csv_path: Path) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)

    by_metric = defaultdict(list)
    for r in results:
        by_metric[r.metric].append(r.to_dict())
    json_path.write_text(json.dumps(dict(by_metric), indent=2), newline="\n")

    with csv_path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for r in results:
            row = r.to_dict()
            row["inputs"] = "; ".join(
                f"{i['metric']}={i['value']:,} ({i['period_type']} {i['end']}, "
                f"revision_type={i['revision_type']})"
                for i in row["inputs"]
            )
            row["provenance_flags"] = "; ".join(row.get("provenance_flags") or ())
            writer.writerow(row)


def format_value(metric: str, value: float) -> str:
    if metric == "free_cash_flow":
        return f"${value:,.0f}"
    if metric in ("current_ratio", "leverage_ratio"):
        return f"{value:.2f}x"
    return f"{value:+.2%}" if "growth" in metric else f"{value:.2%}"


def print_report(entity: str, results, skipped, warnings, json_path: Path, csv_path: Path) -> None:
    print(f"\nEntity: {entity}")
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
            fy_rows = [r for r in rows if r.period_type in ("FY", "instant-FY")]
            q_rows = [r for r in rows if r.period_type in ("Q", "instant-Q")]
            print(f"    periods calculated: {len(rows)}  (FY={len(fy_rows)}, Q={len(q_rows)})")
            if fy_rows:
                latest = fy_rows[-1]
                print(f"    most recent FY ({latest.fiscal_year}): {format_value(metric_key, latest.value)}")
            if q_rows:
                latest = q_rows[-1]
                print(f"    most recent Q  (ending {latest.end}): {format_value(metric_key, latest.value)}")
        if skips:
            print(f"    skipped periods: {len(skips)}")
            for s in skips:
                print(f"      - {s.period_label}: {s.reason}")

    if warnings:
        print("\n" + "=" * 72)
        print("Warnings:")
        for w in warnings:
            print(f"  - {w}")

    total_calculated = len(results)
    total_skipped = len(skipped)
    print("\n" + "=" * 72)
    print(f"Total periods calculated: {total_calculated}")
    print(f"Total periods skipped:    {total_skipped}")
    print(f"\nCalculated JSON: {json_path.relative_to(ROOT)}")
    print(f"Calculated CSV:  {csv_path.relative_to(ROOT)}")


def main() -> None:
    args = parse_args()
    ticker = args.ticker.upper()
    cik = resolve_cik(ticker)

    raw_path = ROOT / "data" / "raw" / f"CIK{cik:010d}.json"
    calculated_json_path = ROOT / "data" / "calculated" / f"{ticker}_calculated.json"
    calculated_csv_path = ROOT / "data" / "calculated" / f"{ticker}_calculated.csv"
    calculated_gaps_json_path = ROOT / "data" / "calculated" / f"{ticker}_calculated_gaps.json"
    company_json_path = ROOT / "data" / "company" / f"{ticker}_company.json"

    company_facts = fetch_company_facts(cik, raw_path, force_refresh=args.refresh)

    company_json_path.parent.mkdir(parents=True, exist_ok=True)
    company_json_path.write_text(json.dumps(build_company_info(company_facts, ticker, cik).to_dict(), indent=2), newline="\n")

    facts_by_metric, normalize_report = normalize_all(company_facts)
    results, skipped, warnings = calculate_all(facts_by_metric)
    save_calculated(results, calculated_json_path, calculated_csv_path)
    save_gaps(skipped, calculated_gaps_json_path)
    print_report(normalize_report["entity"], results, skipped, warnings, calculated_json_path, calculated_csv_path)
    print(f"Calculated gaps JSON: {calculated_gaps_json_path.relative_to(ROOT)} ({len(skipped)} gaps)")


if __name__ == "__main__":
    main()
