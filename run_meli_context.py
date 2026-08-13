#!/usr/bin/env python3
"""Milestone 03 entry point: generate rule-based Insights for MELI.

Usage:
    python3 run_meli_context.py [--refresh]

Reuses the raw SEC data cached by run_meli_ingestion.py and re-runs
normalization + calculation in-process (no new SEC request unless
--refresh or the cache is missing). Writes Insights to data/insights/,
kept separate from data/calculated/ for the same reason each prior layer
is kept separate: this is the most opinionated, narrative layer yet.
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

MELI_CIK = 1099590
MELI_TICKER = "MELI"

ROOT = Path(__file__).parent
RAW_PATH = ROOT / "data" / "raw" / f"CIK{MELI_CIK:010d}.json"
INSIGHTS_JSON_PATH = ROOT / "data" / "insights" / f"{MELI_TICKER}_insights.json"

SIGNAL_MARKER = {
    "positive": "[+]",
    "negative": "[-]",
    "warning": "[!]",
    "neutral": "[ ]",
}


def save_insights(insights) -> None:
    INSIGHTS_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    INSIGHTS_JSON_PATH.write_text(json.dumps([i.to_dict() for i in insights], indent=2))


def print_report(entity: str, insights) -> None:
    print(f"\nEntity: {entity}")
    print("=" * 72)

    by_period_type = defaultdict(list)
    for insight in insights:
        by_period_type[insight.period_type].append(insight)

    for period_type, section_title in (("FY", "Most Recent Fiscal Year"), ("Q", "Most Recent Quarter")):
        section_insights = by_period_type.get(period_type, [])
        print(f"\n[{section_title}]")
        if not section_insights:
            print("    no insights available (insufficient trailing history)")
            continue

        anchor = section_insights[0]
        period_desc = f"FY{anchor.fiscal_year}" if period_type == "FY" else f"Q ending {anchor.end}"
        print(f"    period: {period_desc}")
        for insight in section_insights:
            marker = SIGNAL_MARKER.get(insight.signal, "[?]")
            print(f"    {marker} {insight.topic:<20s} {insight.signal:<9s} {insight.headline}")
            print(f"          {insight.detail}")

    print("\n" + "=" * 72)
    print(f"Total insights generated: {len(insights)}")
    print(f"Insights JSON: {INSIGHTS_JSON_PATH.relative_to(ROOT)}")


def main() -> None:
    force_refresh = "--refresh" in sys.argv

    company_facts = fetch_company_facts(MELI_CIK, RAW_PATH, force_refresh=force_refresh)
    facts_by_metric, normalize_report = normalize_all(company_facts)
    results, _skipped, _warnings = calculate_all(facts_by_metric)

    calculated_by_metric = defaultdict(list)
    for r in results:
        calculated_by_metric[r.metric].append(r)

    insights = generate_insights(calculated_by_metric)
    save_insights(insights)
    print_report(normalize_report["entity"], insights)


if __name__ == "__main__":
    main()
