#!/usr/bin/env python3
"""Milestone 01 entry point: ingest MELI financial data from SEC EDGAR.

Usage:
    python3 run_meli_ingestion.py [--refresh]

--refresh forces a re-download from SEC instead of using the cached raw
JSON in data/raw/.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.normalize import normalize_all
from src.sec_client import fetch_company_facts

MELI_CIK = 1099590
MELI_TICKER = "MELI"

ROOT = Path(__file__).parent
RAW_PATH = ROOT / "data" / "raw" / f"CIK{MELI_CIK:010d}.json"
NORMALIZED_JSON_PATH = ROOT / "data" / "normalized" / f"{MELI_TICKER}_normalized.json"
NORMALIZED_CSV_PATH = ROOT / "data" / "normalized" / f"{MELI_TICKER}_normalized.csv"

CSV_FIELDS = [
    "metric", "label", "statement", "concept", "unit", "period_type",
    "fiscal_year", "start", "end", "value", "form",
    "filed", "accession_number", "filing_fiscal_year", "filing_fiscal_period",
    "revision_type", "original_value", "original_form", "original_filed",
    "original_accession_number",
]


def save_normalized(facts_by_metric: dict) -> None:
    NORMALIZED_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)

    as_json = {
        metric: [f.to_dict() for f in facts]
        for metric, facts in facts_by_metric.items()
    }
    NORMALIZED_JSON_PATH.write_text(json.dumps(as_json, indent=2))

    with NORMALIZED_CSV_PATH.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for facts in facts_by_metric.values():
            for f in facts:
                writer.writerow(f.to_dict())


def print_report(report: dict, facts_by_metric: dict) -> None:
    print(f"\nEntity: {report['entity']} (CIK {report['cik']})")
    print("=" * 72)

    missing = []
    for metric_key, m in report["metrics"].items():
        status = "OK" if m["found"] else "MISSING"
        print(f"\n[{status}] {m['label']}  ({m['statement']})")
        if not m["found"]:
            missing.append(m["label"])
            print(f"    tried concepts: none present in SEC data")
            continue
        print(f"    periods found: {m['periods_found']}"
              f"  (FY={m['fy_periods']}, Q={m['q_periods']}, YTD={m['ytd_periods']})")
        print(f"    concepts available: {', '.join(m['concepts_available'])}")
        print(f"    concepts actually used: {', '.join(m['concepts_used'])}")
        if m["duplicates_resolved"]:
            print(f"    comparative re-reports resolved: {m['duplicates_resolved']}")
        if m["precision_change_periods"]:
            print(f"    precision changes (not restatements): {m['precision_change_periods']}")
        if m["material_restatement_periods"]:
            print(f"    material restatements detected: {m['material_restatement_periods']}")
        if m["unclassified_periods_dropped"]:
            print(f"    periods dropped (unclassifiable duration): {m['unclassified_periods_dropped']}")

        facts = facts_by_metric[metric_key]
        fy_facts = [f for f in facts if f.period_type in ("FY", "instant-FY")]
        if fy_facts:
            latest = fy_facts[-1]
            print(f"    most recent FY: {latest.end}  value={latest.value:,}  "
                  f"(concept={latest.concept}, form={latest.form}, filed={latest.filed})")
            if latest.revision_type == "material_restatement":
                print(f"      >>> MATERIAL RESTATEMENT: original value was {latest.original_value:,} "
                      f"(form={latest.original_form}, filed={latest.original_filed}, "
                      f"accn={latest.original_accession_number})")
            elif latest.revision_type == "precision_change":
                print(f"      (precision change only: originally filed as {latest.original_value:,} "
                      f"form={latest.original_form}, filed={latest.original_filed})")

    print("\n" + "=" * 72)
    if missing:
        print(f"Metrics that could NOT be retrieved: {', '.join(missing)}")
    else:
        print("All requested metrics were retrieved for at least one period.")

    total_periods = sum(m["periods_found"] for m in report["metrics"].values())
    total_precision = sum(m["precision_change_periods"] for m in report["metrics"].values())
    total_material = sum(m["material_restatement_periods"] for m in report["metrics"].values())
    total_none = total_periods - total_precision - total_material
    print(f"\nRevision type totals across all {total_periods} normalized periods:")
    print(f"  none (unchanged):         {total_none}")
    print(f"  precision_change:         {total_precision}")
    print(f"  material_restatement:     {total_material}")

    print(f"\nRaw SEC response:   {RAW_PATH.relative_to(ROOT)}")
    print(f"Normalized JSON:    {NORMALIZED_JSON_PATH.relative_to(ROOT)}")
    print(f"Normalized CSV:     {NORMALIZED_CSV_PATH.relative_to(ROOT)}")


def main() -> None:
    force_refresh = "--refresh" in sys.argv

    company_facts = fetch_company_facts(MELI_CIK, RAW_PATH, force_refresh=force_refresh)
    facts_by_metric, report = normalize_all(company_facts)
    save_normalized(facts_by_metric)
    print_report(report, facts_by_metric)


if __name__ == "__main__":
    main()
