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


class MultiCompanyFrontendTests(unittest.TestCase):
    """Milestone: per-ticker dest folders (sync_ticker) and the companies.json
    manifest (write_manifest) that the frontend's company picker reads."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp_path = Path(self._tmp.name)

        self.dest_root = tmp_path / "dest"
        self.dest_root.mkdir()

        # A fake backend data/ tree with two companies: WITH has valuation
        # data (mirrors MELI), WITHOUT does not (mirrors AAPL/CVNA/KO).
        self.backend_root = tmp_path / "backend"
        for sub in ("company", "take", "insights", "calculated", "synthesis", "read", "cross_context", "diff", "valuation"):
            (self.backend_root / "data" / sub).mkdir(parents=True)

        self._write_required("WITH", name="With Valuation Co", cik=111)
        self._write_required("WITHOUT", name="Without Valuation Co", cik=222)
        (self.backend_root / "data" / "valuation" / "WITH_valuation.json").write_text(json.dumps({"pe_ratio": []}))
        (self.backend_root / "data" / "valuation" / "WITH_valuation_insights.json").write_text(json.dumps([]))

        # sources_for/optional_sources_for are hardcoded to ROOT -- point
        # sync_data.ROOT at our fake backend tree for the duration of each
        # test rather than reimplementing them against a passed-in root.
        self._orig_root = sync_data.ROOT
        sync_data.ROOT = self.backend_root
        self.addCleanup(setattr, sync_data, "ROOT", self._orig_root)

    def _write_required(self, ticker: str, *, name: str, cik: int) -> None:
        d = self.backend_root / "data"
        (d / "company" / f"{ticker}_company.json").write_text(
            json.dumps({"ticker": ticker, "name": name, "cik": cik})
        )
        (d / "take" / f"{ticker}_take.json").write_text(json.dumps({}))
        (d / "insights" / f"{ticker}_insights.json").write_text(json.dumps([]))
        (d / "calculated" / f"{ticker}_calculated.json").write_text(json.dumps({}))
        (d / "synthesis" / f"{ticker}_synthesis.json").write_text(json.dumps({}))
        (d / "read" / f"{ticker}_read.json").write_text(json.dumps({}))
        (d / "cross_context" / f"{ticker}_cross_context.json").write_text(json.dumps({"FY": [], "Q": []}))
        (d / "diff" / f"{ticker}_diff.json").write_text(json.dumps({}))

    def test_sync_ticker_writes_into_its_own_subfolder_only(self):
        sync_data.sync_ticker("WITH", self.dest_root)
        self.assertTrue((self.dest_root / "WITH" / "company.json").exists())
        self.assertTrue((self.dest_root / "WITH" / "valuation.json").exists())
        # Nothing else was created.
        self.assertEqual([p.name for p in self.dest_root.iterdir()], ["WITH"])

    def test_sync_ticker_without_valuation_has_no_optional_files(self):
        sync_data.sync_ticker("WITHOUT", self.dest_root)
        self.assertTrue((self.dest_root / "WITHOUT" / "company.json").exists())
        self.assertFalse((self.dest_root / "WITHOUT" / "valuation.json").exists())
        self.assertFalse((self.dest_root / "WITHOUT" / "valuation_insights.json").exists())

    def test_syncing_two_tickers_does_not_leak_between_folders(self):
        # The regression this whole milestone protects against, at the
        # per-folder level: syncing WITH then WITHOUT must not leave WITH's
        # valuation files inside WITHOUT's own subfolder.
        sync_data.sync_ticker("WITH", self.dest_root)
        sync_data.sync_ticker("WITHOUT", self.dest_root)
        self.assertTrue((self.dest_root / "WITH" / "valuation.json").exists())
        self.assertFalse((self.dest_root / "WITHOUT" / "valuation.json").exists())

    def test_write_manifest_includes_only_synced_tickers_in_given_order(self):
        sync_data.sync_ticker("WITH", self.dest_root)
        # WITHOUT is registered but deliberately never synced here.
        sync_data.write_manifest(self.dest_root, ["WITHOUT", "WITH"])
        manifest = json.loads((self.dest_root / "companies.json").read_text())
        self.assertEqual(manifest, [{"ticker": "WITH", "name": "With Valuation Co", "cik": 111}])

    def test_write_manifest_reflects_all_previously_synced_tickers(self):
        # A single-ticker sync's manifest write must not drop companies
        # synced in an earlier invocation (e.g. `sync_data.py MELI` after
        # `sync_data.py --all` shouldn't shrink the picker to one company).
        sync_data.sync_ticker("WITH", self.dest_root)
        sync_data.sync_ticker("WITHOUT", self.dest_root)
        sync_data.write_manifest(self.dest_root, ["WITH", "WITHOUT"])
        manifest = json.loads((self.dest_root / "companies.json").read_text())
        self.assertEqual(
            manifest,
            [
                {"ticker": "WITH", "name": "With Valuation Co", "cik": 111},
                {"ticker": "WITHOUT", "name": "Without Valuation Co", "cik": 222},
            ],
        )


if __name__ == "__main__":
    unittest.main()
