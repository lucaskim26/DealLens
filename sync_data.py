#!/usr/bin/env python3
"""Copy one company's generated backend JSON into frontend/public/data/ for
the frontend to fetch as static assets.

The frontend never reads the backend's data/ directory directly (it's a
Vite dev/build server, not a Python process) -- this script is the one
explicit, inspectable sync step between the two. Re-run it after any
backend pipeline run to refresh what the frontend serves.

Usage:
    python3 sync_data.py [TICKER]

TICKER defaults to MELI (backward compatible with Milestones 01-05).
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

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


def main() -> None:
    ticker = (sys.argv[1] if len(sys.argv) > 1 else "MELI").upper()
    DEST.mkdir(parents=True, exist_ok=True)
    sync_required(sources_for(ticker), DEST, ticker)
    sync_optional(optional_sources_for(ticker), DEST, ticker)


if __name__ == "__main__":
    main()
