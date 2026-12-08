#!/usr/bin/env python3
"""Milestone 08 entry point: fetch and cache weekly stock prices for a company.

Usage:
    python3 fetch_market_data.py [TICKER] [--refresh]

TICKER defaults to MELI. Must be present in src/companies.py's
TICKER_TO_CIK registry -- reuses the SAME ticker registry as the SEC
pipeline (Alpha Vantage and SEC both key off the same ticker symbol),
rather than maintaining a second, separate company list.

Weekly, not daily: Alpha Vantage's free tier does not include full history
for TIME_SERIES_DAILY (outputsize=full is premium-only); TIME_SERIES_WEEKLY
does, back to 2007 for MELI -- see src/market_data.py's module docstring
for the full reasoning.

Requires the DEALLENS_ALPHA_VANTAGE_KEY environment variable (see
src/market_data.py). Caches the raw Alpha Vantage response to
data/market/{TICKER}_prices_raw.json (source of truth, mirrors data/raw/)
and a parsed, ready-to-consume series to data/market/{TICKER}_prices.json
(mirrors data/normalized/).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.companies import resolve_cik
from src.market_data import MarketDataError, fetch_weekly_prices, parse_weekly_prices

ROOT = Path(__file__).parent


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ticker", nargs="?", default="MELI", help="Ticker symbol (default: MELI)")
    parser.add_argument("--refresh", action="store_true", help="Force re-download from Alpha Vantage")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    ticker = args.ticker.upper()
    resolve_cik(ticker)  # validates the ticker is registered; raises UnknownTickerError if not

    raw_path = ROOT / "data" / "market" / f"{ticker}_prices_raw.json"
    parsed_path = ROOT / "data" / "market" / f"{ticker}_prices.json"

    try:
        raw = fetch_weekly_prices(ticker, raw_path, force_refresh=args.refresh)
    except MarketDataError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    prices = parse_weekly_prices(raw)
    parsed_path.parent.mkdir(parents=True, exist_ok=True)
    parsed_path.write_text(json.dumps([{"date": p.date, "close": p.close} for p in prices], indent=2), newline="\n")

    print(f"\nTicker: {ticker}")
    print("=" * 72)
    print(f"Weekly closes cached: {len(prices)}")
    if prices:
        print(f"Date range: {prices[0].date} -> {prices[-1].date}")
        print(f"Most recent close ({prices[-1].date}): ${prices[-1].close:,.2f}")
    print(f"\nRaw cache:    {raw_path.relative_to(ROOT)}")
    print(f"Parsed cache: {parsed_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
