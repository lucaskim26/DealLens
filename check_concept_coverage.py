#!/usr/bin/env python3
"""Standalone diagnostic: scan a company's raw SEC XBRL concepts for likely
revenue/asset/liability/cash/income tags not present in concept_map.py's
fallback lists.

Usage:
    python3 check_concept_coverage.py TICKER_OR_CIK [--refresh]

Every metric-mapping gap DealLens has found so far (MELI's
SalesRevenueServicesNet, KO's SalesRevenueGoodsNet) was found by eyeballing
raw SEC data ad hoc, once per company, after noticing suspiciously low
period coverage downstream. This makes that repeatable instead of a
one-off investigation each time (see VALIDATION_REPORT.md, Part 3 item 6:
"any future company's inevitable first-onboarding concept gaps").

Strictly diagnostic. This script only reads data/raw/ (or fetches it, same
as the other run_meli_*.py entry points) and concept_map.py's METRIC_SPECS
-- it never writes to concept_map.py or any other file. Deciding whether a
flagged concept is a real gap, and adding it to the right fallback list at
the right priority, is a deliberate human judgment call (see the KO
SalesRevenueGoodsNet comment in concept_map.py for what that judgment
looks like), not something to automate.

The keyword match is intentionally shallow -- it flags any us-gaap concept
name containing one of a handful of financial-statement keywords, whether
or not it's actually relevant to one of DealLens's tracked metrics. It
does not know what "revenue" means, only that the substring "Revenue"
appears in an element name. Expect noise (e.g. "Cash" also matches
unrelated concepts like RestrictedCash or CashConversionCycle); the point
is a manageable candidate list for a human to scan, not a final verdict.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.companies import resolve_cik
from src.concept_map import METRIC_SPECS
from src.sec_client import fetch_company_facts

ROOT = Path(__file__).parent

KEYWORDS = ("Revenue", "Sales", "Assets", "Liabilities", "Cash", "Income")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("company", help="Ticker (e.g. KO) already in src/companies.py, or a raw numeric SEC CIK")
    parser.add_argument("--refresh", action="store_true", help="Force re-download from SEC")
    return parser.parse_args()


def resolve_company(company: str) -> tuple[int, str]:
    """(cik, display_label). Accepts either a ticker already registered in
    src/companies.py or a raw numeric CIK -- this tool is meant to be
    usable BEFORE a company is onboarded (that's exactly when concept
    gaps matter most), so it doesn't require the ticker to be registered."""
    if company.isdigit():
        cik = int(company)
        return cik, f"CIK {cik}"
    cik = resolve_cik(company)  # raises UnknownTickerError with guidance if not registered
    return cik, company.upper()


def already_mapped_concepts() -> set[str]:
    """Every concept name present in ANY MetricSpec's fallback list, across
    every metric -- the question is "does concept_map.py already know this
    concept exists at all," not "is this concept mapped to THIS metric,"
    since a concept unrelated to one metric may already be handled
    elsewhere."""
    return {concept for spec in METRIC_SPECS for concept in spec.concepts}


def scan(company_facts: dict, mapped: set[str]) -> list[dict]:
    us_gaap = company_facts.get("facts", {}).get("us-gaap", {})
    candidates = []
    for concept, concept_data in us_gaap.items():
        if concept in mapped:
            continue
        if not any(keyword.lower() in concept.lower() for keyword in KEYWORDS):
            continue

        units = concept_data.get("units", {})
        period_count = sum(len(facts) for facts in units.values())
        ends = [f["end"] for facts in units.values() for f in facts if "end" in f]

        candidates.append({
            "concept": concept,
            "units": sorted(units.keys()),
            "period_count": period_count,
            "earliest_end": min(ends) if ends else None,
            "latest_end": max(ends) if ends else None,
        })

    candidates.sort(key=lambda c: -c["period_count"])
    return candidates


def print_report(label: str, candidates: list[dict]) -> None:
    print(f"\nConcept coverage scan: {label}")
    print("=" * 72)
    print(f"Keywords: {', '.join(KEYWORDS)}")
    print("(Concepts already present in any concept_map.py fallback list are excluded.)")

    if not candidates:
        print("\nNo unmapped candidate concepts found.")
    else:
        print(f"\n{len(candidates)} candidate concept(s), most-reported first:\n")
        for c in candidates:
            print(f"  {c['concept']}")
            print(f"      periods: {c['period_count']:<5d} units: {', '.join(c['units']) or '(none)'}"
                  f"   range: {c['earliest_end']} -> {c['latest_end']}")

    print("\n" + "=" * 72)
    print("Diagnostic only -- concept_map.py was NOT modified.")
    print("Review each candidate manually before deciding whether it's a real gap")
    print("worth adding, and at what fallback priority (see concept_map.py's")
    print("existing comments for how that decision has been made before).")


def main() -> None:
    args = parse_args()
    cik, label = resolve_company(args.company)

    raw_path = ROOT / "data" / "raw" / f"CIK{cik:010d}.json"
    company_facts = fetch_company_facts(cik, raw_path, force_refresh=args.refresh)

    candidates = scan(company_facts, already_mapped_concepts())
    print_report(label, candidates)


if __name__ == "__main__":
    main()
