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
    ]


def main() -> None:
    ticker = (sys.argv[1] if len(sys.argv) > 1 else "MELI").upper()
    DEST.mkdir(parents=True, exist_ok=True)

    for source, dest_name in sources_for(ticker):
        if not source.exists():
            raise FileNotFoundError(
                f"{source} does not exist -- run the corresponding run_meli_*.py "
                f"{ticker} script first to generate it."
            )
        dest_path = DEST / dest_name
        shutil.copyfile(source, dest_path)
        print(f"copied {source.relative_to(ROOT)} -> {dest_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
