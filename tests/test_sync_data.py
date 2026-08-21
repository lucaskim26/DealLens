"""Tests for sync_data.py -- specifically the stale-optional-file
regression this test exists to catch: syncing a company without valuation
data after one WITH valuation data must remove the leftover destination
files, not just skip copying new ones over them.

sync_required/sync_optional take dest_dir as an explicit parameter (rather
than the module's own DEST constant) precisely so this is testable against
a throwaway directory instead of the real frontend/public/data/.

Run with:
    python3 -m unittest discover -s tests
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import sync_data


class SyncOptionalStaleFileTests(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp_path = Path(self._tmp.name)

        self.dest_dir = tmp_path / "dest"
        self.dest_dir.mkdir()

        # A fake "source" tree with two tickers: WITH has both optional
        # files (mirrors MELI); WITHOUT has neither (mirrors AAPL).
        self.source_dir = tmp_path / "source"
        self.source_dir.mkdir()
        (self.source_dir / "WITH_valuation.json").write_text(json.dumps({"pe_ratio": []}))
        (self.source_dir / "WITH_valuation_insights.json").write_text(json.dumps([]))

    def _optional_sources(self, ticker: str) -> list[tuple[Path, str]]:
        return [
            (self.source_dir / f"{ticker}_valuation.json", "valuation.json"),
            (self.source_dir / f"{ticker}_valuation_insights.json", "valuation_insights.json"),
        ]

    def test_stale_optional_files_removed_then_restored_across_syncs(self):
        # 1. Sync a company WITH valuation data.
        sync_data.sync_optional(self._optional_sources("WITH"), self.dest_dir, "WITH")
        self.assertTrue((self.dest_dir / "valuation.json").exists())
        self.assertTrue((self.dest_dir / "valuation_insights.json").exists())

        # 2. Sync a company WITHOUT valuation data -- this is the actual
        # failure mode: before the fix, the files from step 1 were left
        # behind and would be served as if they belonged to this company.
        sync_data.sync_optional(self._optional_sources("WITHOUT"), self.dest_dir, "WITHOUT")
        self.assertFalse((self.dest_dir / "valuation.json").exists())
        self.assertFalse((self.dest_dir / "valuation_insights.json").exists())

        # 3. Sync back to the company WITH valuation data -- must reappear.
        sync_data.sync_optional(self._optional_sources("WITH"), self.dest_dir, "WITH")
        self.assertTrue((self.dest_dir / "valuation.json").exists())
        self.assertTrue((self.dest_dir / "valuation_insights.json").exists())
        self.assertEqual(
            json.loads((self.dest_dir / "valuation_insights.json").read_text()), []
        )

    def test_no_op_when_neither_source_nor_destination_exist(self):
        # No prior sync at all -- must not attempt to unlink a nonexistent
        # file (would raise FileNotFoundError) and must fall through to
        # the plain "skipped" case cleanly.
        sync_data.sync_optional(self._optional_sources("NEVER_SYNCED"), self.dest_dir, "NEVER_SYNCED")
        self.assertFalse((self.dest_dir / "valuation.json").exists())
        self.assertFalse((self.dest_dir / "valuation_insights.json").exists())


if __name__ == "__main__":
    unittest.main()
