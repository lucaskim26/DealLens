#!/usr/bin/env python3
"""Copy generated backend JSON into frontend/public/data/{TICKER}/ for the
frontend to fetch as static assets, one subfolder per company.

The frontend never reads the backend's data/ directory directly (it's a
Vite dev/build server, not a Python process) -- this script is the one
explicit, inspectable sync step between the two. Re-run it after any
backend pipeline run to refresh what the frontend serves.

Usage:
    python3 sync_data.py [TICKER]   # sync one company (default MELI)
    python3 sync_data.py --all      # sync every company in TICKER_TO_CIK

Either form also regenerates companies.json, the manifest the frontend's
company picker reads -- built from TICKER_TO_CIK (src/companies.py), the
same registry every run_meli_*.py script already uses, so there is no
second hardcoded company list.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from src.companies import TICKER_TO_CIK

ROOT = Path(__file__).parent
DEST = ROOT / "frontend" / "public" / "data"


def sources_for(ticker: str) -> list[tuple[Path, str]]:
    # (source path, destination filename) -- destination names are stable
    # and ticker-agnostic ("take.json" not "{TICKER}_take.json") so the
    # frontend doesn't need to know which ticker it's displaying; company
    # identity is carried in company.json instead (Milestone 06).
    return [
        (ROOT / "data" / "company" / f"{ticker}_company.json", "company.json"),
        (ROOT / "data" / "take" / f"{ticker}_take.json", "take.json"),
        (ROOT / "data" / "insights" / f"{ticker}_insights.json", "insights.json"),
        (ROOT / "data" / "calculated" / f"{ticker}_calculated.json", "calculated.json"),
        # Milestone 09B: synthesis is a normal required artifact now -- any
        # company with a Take can produce one (Fundamentals-only synthesis
        # is a valid, expected result, not a degraded state), unlike
        # valuation.json below, which genuinely doesn't exist until a
        # market-data run has happened for that company.
        (ROOT / "data" / "synthesis" / f"{ticker}_synthesis.json", "synthesis.json"),
        # Milestone 14: read.json and cross_context.json are generated
        # unconditionally by run_meli_read.py/run_meli_cross_context.py for
        # any company with a Take -- same "required, not degraded" status
        # as synthesis.json above, not the market-data-dependent case
        # optional_sources_for handles below.
        (ROOT / "data" / "read" / f"{ticker}_read.json", "read.json"),
        (ROOT / "data" / "cross_context" / f"{ticker}_cross_context.json", "cross_context.json"),
        # Milestone 15: diff.json is generated unconditionally by
        # run_meli_diff.py for any company with a current-period Take --
        # same "required, not degraded" status as the artifacts above.
        (ROOT / "data" / "diff" / f"{ticker}_diff.json", "diff.json"),
    ]


def optional_sources_for(ticker: str) -> list[tuple[Path, str]]:
    # Milestone 08: Valuation is its own, optional pipeline stage (needs a
    # market-data API key via fetch_market_data.py) -- its absence
    # shouldn't block syncing the Fundamentals data every other company
    # already has, so these are copied best-effort rather than required.
    return [
        (ROOT / "data" / "valuation" / f"{ticker}_valuation.json", "valuation.json"),
        (ROOT / "data" / "valuation" / f"{ticker}_valuation_insights.json", "valuation_insights.json"),
    ]


def _fmt(path: Path) -> str:
    """Relative-to-ROOT for nicer console output when possible (always true
    in normal usage, where dest_dir is DEST); falls back to the path as-is
    so this never raises for a caller (e.g. a test) using a directory
    outside ROOT."""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def sync_required(sources: list[tuple[Path, str]], dest_dir: Path, ticker: str) -> None:
    """Copies every required source; raises if one is missing."""
    for source, dest_name in sources:
        if not source.exists():
            raise FileNotFoundError(
                f"{source} does not exist -- run the corresponding run_meli_*.py "
                f"{ticker} script first to generate it."
            )
        dest_path = dest_dir / dest_name
        shutil.copyfile(source, dest_path)
        print(f"copied {_fmt(source)} -> {_fmt(dest_path)}")


def sync_optional(sources: list[tuple[Path, str]], dest_dir: Path, ticker: str) -> None:
    """Copies each optional source that exists. For one that doesn't,
    removes any stale destination file left over from a previous sync of a
    DIFFERENT ticker -- e.g. syncing AAPL (no valuation data yet) after
    MELI (which has it) must not leave MELI's valuation.json being served
    as if it were AAPL's. "Not generated for this company" has to be
    reflected on disk, not just in a printed message."""
    for source, dest_name in sources:
        dest_path = dest_dir / dest_name
        if not source.exists():
            if dest_path.exists():
                dest_path.unlink()
                print(
                    f"removed stale {_fmt(dest_path)} ({_fmt(source)} does not exist for "
                    f"{ticker} -- run fetch_market_data.py and run_meli_valuation.py {ticker} "
                    f"first to regenerate it)"
                )
            else:
                print(
                    f"skipped {_fmt(source)} (not generated yet -- run "
                    f"fetch_market_data.py and run_meli_valuation.py {ticker} first)"
                )
            continue
        shutil.copyfile(source, dest_path)
        print(f"copied {_fmt(source)} -> {_fmt(dest_path)}")


def sync_ticker(ticker: str, dest_root: Path) -> None:
    """Syncs one company into its own dest_root/{TICKER}/ subfolder."""
    ticker_dest = dest_root / ticker
    ticker_dest.mkdir(parents=True, exist_ok=True)
    sync_required(sources_for(ticker), ticker_dest, ticker)
    sync_optional(optional_sources_for(ticker), ticker_dest, ticker)


def write_manifest(dest_root: Path, tickers: list[str]) -> None:
    """Regenerates companies.json from every registered ticker that has
    already been synced (has a dest_root/{TICKER}/company.json on disk) --
    not just the ticker(s) synced in this invocation, so e.g. running this
    for MELI alone doesn't drop AAPL/CVNA/KO from the manifest. Each entry
    is read back from its own synced company.json, so the manifest always
    matches exactly what's being served, never a separate source of truth."""
    manifest = []
    for ticker in tickers:
        company_path = dest_root / ticker / "company.json"
        if not company_path.exists():
            continue
        manifest.append(json.loads(company_path.read_text()))
    manifest_path = dest_root / "companies.json"
    manifest_path.write_text(json.dumps(manifest, indent=2))
    print(f"wrote {_fmt(manifest_path)} ({len(manifest)} companies)")


def main() -> None:
    args = sys.argv[1:]
    if args and args[0] == "--all":
        tickers = sorted(TICKER_TO_CIK)
    else:
        tickers = [(args[0] if args else "MELI").upper()]

    DEST.mkdir(parents=True, exist_ok=True)
    for ticker in tickers:
        sync_ticker(ticker, DEST)

    write_manifest(DEST, sorted(TICKER_TO_CIK))


if __name__ == "__main__":
    main()
