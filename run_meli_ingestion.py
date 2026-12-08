#!/usr/bin/env python3
"""Milestone 01 entry point: ingest a company's financial data from SEC EDGAR.

Usage:
    python3 run_meli_ingestion.py [TICKER] [--refresh]

TICKER defaults to MELI (backward compatible with Milestones 01-05).
Must be present in src/companies.py's TICKER_TO_CIK registry.

--refresh forces a re-download from SEC instead of using the cached raw
JSON in data/raw/.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.companies import build_company_info, resolve_cik
from src.normalize import normalize_all
from src.sec_client import fetch_company_facts

ROOT = Path(__file__).parent

CSV_FIELDS = [
    "metric", "label", "statement", "concept", "unit", "period_type",
    "fiscal_year", "fiscal_period", "start", "end", "value", "form",
    "filed", "accession_number", "filing_fiscal_year", "filing_fiscal_period",
    "revision_type", "original_value", "original_form", "original_filed",
    "original_accession_number",
    # Milestone 15.7. The JSON keeps `derivation` as a nested object; CSV
    # cannot, so it is flattened into the eight columns below rather than
    # dropped. `derived` and `derivation_method` record whether and how;
    # the remaining six -- period_type, end and value for each of the
    # minuend and subtrahend -- are the operand columns, and they are what
    # let a reader restate the arithmetic and check it by hand:
    # minuend_value - subtrahend_value must equal `value`.
    "derived", "derivation_method",
    "derivation_minuend_period_type", "derivation_minuend_end", "derivation_minuend_value",
    "derivation_subtrahend_period_type", "derivation_subtrahend_end", "derivation_subtrahend_value",
    # Milestone 15.9. Same treatment as `derivation` above: the JSON keeps
    # `scale_correction` as a nested object, CSV cannot, so it is flattened
    # into these five columns rather than dropped. `scale_rejected_value`
    # is the observation that was set aside -- kept visible so a reader can
    # see both readings, not just the surviving one.
    "scale_corrected", "scale_rule", "scale_factor",
    "scale_selected_value", "scale_rejected_value",
]


def _csv_row(fact) -> dict:
    """One NormalizedFact as a flat CSV row, with `derivation` expanded.

    A reported fact leaves every derivation column empty -- not "false" or
    "n/a" -- so scanning the column shows derived rows and nothing else."""
    row = fact.to_dict()
    correction = row.pop("scale_correction", None)
    row["scale_corrected"] = bool(correction)
    if correction:
        row["scale_rule"] = correction["rule"]
        row["scale_factor"] = correction["scale_factor"]
        row["scale_selected_value"] = correction["selected_value"]
        row["scale_rejected_value"] = correction["rejected_value"]
    derivation = row.pop("derivation", None)
    row["derived"] = bool(derivation)
    if derivation:
        row["derivation_method"] = derivation["method"]
        for operand in derivation["operands"]:
            prefix = f"derivation_{operand['role']}"
            row[f"{prefix}_period_type"] = operand["period_type"]
            row[f"{prefix}_end"] = operand["end"]
            row[f"{prefix}_value"] = operand["value"]
    return row


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ticker", nargs="?", default="MELI", help="Ticker symbol (default: MELI)")
    parser.add_argument("--refresh", action="store_true", help="Force re-download from SEC")
    return parser.parse_args()


def save_normalized(facts_by_metric: dict, json_path: Path, csv_path: Path) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)

    as_json = {
        metric: [f.to_dict() for f in facts]
        for metric, facts in facts_by_metric.items()
    }
    json_path.write_text(json.dumps(as_json, indent=2), newline="\n")

    with csv_path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for facts in facts_by_metric.values():
            for f in facts:
                writer.writerow(_csv_row(f))


def print_report(report: dict, facts_by_metric: dict, raw_path: Path, json_path: Path, csv_path: Path) -> None:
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
        if m["fiscal_year_fallback_count"]:
            print(f"    !! fiscal_year used calendar-year fallback (no plausible SEC fy "
                  f"available -- correct only if this filer's fiscal year is calendar-year): "
                  f"{m['fiscal_year_fallback_count']} period(s)")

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

    print(f"\nRaw SEC response:   {raw_path.relative_to(ROOT)}")
    print(f"Normalized JSON:    {json_path.relative_to(ROOT)}")
    print(f"Normalized CSV:     {csv_path.relative_to(ROOT)}")


def main() -> None:
    args = parse_args()
    ticker = args.ticker.upper()
    cik = resolve_cik(ticker)

    raw_path = ROOT / "data" / "raw" / f"CIK{cik:010d}.json"
    normalized_json_path = ROOT / "data" / "normalized" / f"{ticker}_normalized.json"
    normalized_csv_path = ROOT / "data" / "normalized" / f"{ticker}_normalized.csv"
    company_json_path = ROOT / "data" / "company" / f"{ticker}_company.json"

    company_facts = fetch_company_facts(cik, raw_path, force_refresh=args.refresh)

    company_json_path.parent.mkdir(parents=True, exist_ok=True)
    company_json_path.write_text(json.dumps(build_company_info(company_facts, ticker, cik).to_dict(), indent=2), newline="\n")

    facts_by_metric, report = normalize_all(company_facts)
    save_normalized(facts_by_metric, normalized_json_path, normalized_csv_path)
    print_report(report, facts_by_metric, raw_path, normalized_json_path, normalized_csv_path)


if __name__ == "__main__":
    main()
