#!/usr/bin/env python3
"""Copy generated backend JSON into frontend/public/data/ for the frontend
to fetch as static assets.

The frontend never reads the backend's data/ directory directly (it's a
Vite dev/build server, not a Python process) -- this script is the one
explicit, inspectable sync step between the two. Re-run it after any
backend pipeline run to refresh what the frontend serves.

Usage:
    python3 sync_data.py
"""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).parent
DEST = ROOT / "frontend" / "public" / "data"

# (source path, destination filename) -- destination names are stable and
# ticker-agnostic ("take.json" not "MELI_take.json") so the frontend doesn't
# need to know which ticker it's displaying; that's a later-milestone concern.
SOURCES = [
    (ROOT / "data" / "take" / "MELI_take.json", "take.json"),
    (ROOT / "data" / "insights" / "MELI_insights.json", "insights.json"),
    (ROOT / "data" / "calculated" / "MELI_calculated.json", "calculated.json"),
]


def main() -> None:
    DEST.mkdir(parents=True, exist_ok=True)

    for source, dest_name in SOURCES:
        if not source.exists():
            raise FileNotFoundError(
                f"{source} does not exist -- run the corresponding run_meli_*.py "
                f"script first to generate it."
            )
        dest_path = DEST / dest_name
        shutil.copyfile(source, dest_path)
        print(f"copied {source.relative_to(ROOT)} -> {dest_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
