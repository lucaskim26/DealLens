#!/usr/bin/env python3
"""Milestone 12.2 entry point: generate the DealLens Read for a company.

Usage:
    python3 run_meli_read.py [TICKER] [--refresh]

Reuses the raw SEC data cached by run_meli_ingestion.py and re-runs
normalization + calculation + context generation + synthesis in-process
(no new SEC request unless --refresh or the cache is missing), the same
pattern every other run_meli_*.py script follows. If
data/market/{TICKER}_prices.json exists, also computes the Valuation axis;
if it doesn't, Valuation is simply unavailable for every period -- a
legitimate, expected state (see src/synthesis.py), not an error.

Read does not discover new information: `headline` is always exactly
Synthesis's own label. What Read adds is `evidence_status` and `caveats`,
built from the structured EvidenceGaps calculations.py/context.py/
valuation.py already compute (Milestone 12.1) -- see src/read.py's module
docstring for the join/filter logic that turns dozens of period-level
gaps into a handful of topic-level caveats naming the dominant root cause.

Writes to data/read/, its own pipeline stage, parallel to (never feeding
into) data/take/, data/valuation/, and data/synthesis/.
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
from src.context import generate_insights, generate_valuation_insights
from src.market_data import load_parsed_prices
from src.normalize import normalize_all
from src.read import generate_reads_all
from src.sec_client import fetch_company_facts
from src.synthesis import synthesize_all
from src.take import synthesize_takes
from src.valuation import calculate_all_valuation_metrics

ROOT = Path(__file__).parent

SECTION_TITLE = {"FY": "Most Recent Fiscal Year", "Q": "Most Recent Quarter"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ticker", nargs="?", default="MELI", help="Ticker symbol (default: MELI)")
    parser.add_argument("--refresh", action="store_true", help="Force re-download of SEC data (not market prices)")
    return parser.parse_args()


def save_reads(reads: dict, json_path: Path) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps({k: v.to_dict() for k, v in reads.items()}, indent=2), newline="\n")


def print_report(entity: str, reads: dict, json_path: Path) -> None:
    print(f"\nEntity: {entity}")
    print("=" * 72)

    for period_type in ("FY", "Q"):
        print(f"\n[{SECTION_TITLE[period_type]}]")
        read = reads.get(period_type)
        if read is None:
            print("    no read available (no synthesis for this period)")
            continue

        print(f"    Headline:        {read.headline}")
        print(f"    Evidence Status: {read.evidence_status}")
        if read.caveats:
            print(f"    Caveats ({len(read.caveats)}):")
            for caveat in read.caveats:
                print(f"      - {caveat}")
        else:
            print("    Caveats: (none -- both axes fully covered and internally consistent)")

    print("\n" + "=" * 72)
    print(f"Read JSON: {json_path.relative_to(ROOT)}")


def main() -> None:
    args = parse_args()
    ticker = args.ticker.upper()
    cik = resolve_cik(ticker)

    raw_path = ROOT / "data" / "raw" / f"CIK{cik:010d}.json"
    prices_path = ROOT / "data" / "market" / f"{ticker}_prices.json"
    read_json_path = ROOT / "data" / "read" / f"{ticker}_read.json"

    company_facts = fetch_company_facts(cik, raw_path, force_refresh=args.refresh)
    entity = build_company_info(company_facts, ticker, cik).name

    facts_by_metric, _normalize_report = normalize_all(company_facts)
    fundamental_results, fundamental_skipped, _warnings = calculate_all(facts_by_metric)
    calculated_by_metric = defaultdict(list)
    for r in fundamental_results:
        calculated_by_metric[r.metric].append(r)

    insights, insights_skipped = generate_insights(calculated_by_metric)
    takes = synthesize_takes(insights, insights_skipped)

    period_level_gaps = [s.to_evidence_gap() for s in fundamental_skipped]
    topic_level_gaps = [s.to_evidence_gap() for s in insights_skipped]

    if prices_path.exists():
        prices = load_parsed_prices(prices_path)
        valuation_results, valuation_skipped = calculate_all_valuation_metrics(
            facts_by_metric, calculated_by_metric, prices
        )
        valuation_by_metric = defaultdict(list)
        for r in valuation_results:
            valuation_by_metric[r.metric].append(r)
        valuation_insights, valuation_insights_skipped = generate_valuation_insights(valuation_by_metric)
        period_level_gaps.extend(s.to_evidence_gap() for s in valuation_skipped)
        topic_level_gaps.extend(s.to_evidence_gap() for s in valuation_insights_skipped)
    else:
        print(
            f"Note: {prices_path.relative_to(ROOT)} not found -- Valuation axis will be "
            f"unavailable for every period. Run fetch_market_data.py {ticker} and "
            f"run_meli_valuation.py {ticker} first for a full read.",
            file=sys.stderr,
        )
        valuation_insights = []
        valuation_results = []

    # M16.2: see run_meli_synthesis.py -- the reading carries its own
    # provenance disclosure, so the figures have to reach it.
    synthesis_by_period = synthesize_all(takes, valuation_insights, valuation_results)
    reads = generate_reads_all(synthesis_by_period, topic_level_gaps, period_level_gaps)
    save_reads(reads, read_json_path)
    print_report(entity, reads, read_json_path)


if __name__ == "__main__":
    main()
