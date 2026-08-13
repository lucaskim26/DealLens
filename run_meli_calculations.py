#!/usr/bin/env python3
"""Milestone 02 entry point: derive margins, YoY growth, and FCF for MELI.

Usage:
    python3 run_meli_calculations.py [--refresh]

Reuses the raw SEC data cached by run_meli_ingestion.py (data/raw/) and
re-runs normalization in-process -- no new SEC request unless --refresh or
the cache is missing. Writes derived metrics to data/calculated/, kept
separate from data/normalized/ since these are an opinionated derived
layer, not a faithful transcription of SEC data.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.calculations import calculate_all
from src.normalize import normalize_all
from src.sec_client import fetch_company_facts

MELI_CIK = 1099590
MELI_TICKER = "MELI"

ROOT = Path(__file__).parent
RAW_PATH = ROOT / "data" / "raw" / f"CIK{MELI_CIK:010d}.json"
CALCULATED_JSON_PATH = ROOT / "data" / "calculated" / f"{MELI_TICKER}_calculated.json"
CALCULATED_CSV_PATH = ROOT / "data" / "calculated" / f"{MELI_TICKER}_calculated.csv"

CSV_FIELDS = [
    "metric", "label", "period_type", "fiscal_year", "end", "value", "unit",
    "inputs",
]

METRIC_ORDER = [
    "gross_margin", "operating_margin", "net_income_margin",
    "revenue_yoy_growth", "free_cash_flow",
]


def save_calculated(results) -> None:
    CALCULATED_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)

    by_metric = defaultdict(list)
    for r in results:
        by_metric[r.metric].append(r.to_dict())
    CALCULATED_JSON_PATH.write_text(json.dumps(dict(by_metric), indent=2))

    with CALCULATED_CSV_PATH.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for r in results:
            row = r.to_dict()
            row["inputs"] = "; ".join(
                f"{i['metric']}={i['value']:,} ({i['period_type']} {i['end']}, "
                f"revision_type={i['revision_type']})"
                for i in row["inputs"]
            )
            writer.writerow(row)


def format_value(metric: str, value: float) -> str:
    if metric == "free_cash_flow":
        return f"${value:,.0f}"
    return f"{value:+.2%}" if "growth" in metric else f"{value:.2%}"


def print_report(entity: str, results, skipped, warnings) -> None:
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
    print(f"\nCalculated JSON: {CALCULATED_JSON_PATH.relative_to(ROOT)}")
    print(f"Calculated CSV:  {CALCULATED_CSV_PATH.relative_to(ROOT)}")


def main() -> None:
    force_refresh = "--refresh" in sys.argv

    company_facts = fetch_company_facts(MELI_CIK, RAW_PATH, force_refresh=force_refresh)
    facts_by_metric, normalize_report = normalize_all(company_facts)
    results, skipped, warnings = calculate_all(facts_by_metric)
    save_calculated(results)
    print_report(normalize_report["entity"], results, skipped, warnings)


if __name__ == "__main__":
    main()
