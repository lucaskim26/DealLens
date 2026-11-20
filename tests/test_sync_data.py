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
from src import provenance


def _fact(metric: str, end: str, value: float, *, derivation) -> dict:
    """A normalized-fact dict with just the keys build_derivation_index reads."""
    return {
        "metric": metric, "label": metric.title(), "unit": "USD",
        "period_type": "Q", "fiscal_year": 2026, "fiscal_period": "Q2",
        "start": "2026-04-01", "end": end, "value": value,
        "derivation": derivation,
    }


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
        for sub in ("company", "take", "insights", "calculated", "synthesis", "read",
                    "cross_context", "diff", "valuation", "normalized"):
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
        # Milestone 15.8: derivations.json is generated from this, so it is
        # a required source like the rest. One reported fact and one derived
        # one, so every test here exercises the filter rather than a
        # trivially empty index.
        (d / "normalized" / f"{ticker}_normalized.json").write_text(
            json.dumps(
                {
                    "revenue": [
                        _fact("revenue", "2026-03-31", 100.0, derivation=None),
                        _fact(
                            "revenue",
                            "2026-06-30",
                            150.0,
                            derivation={
                                "method": "ytd_subtraction",
                                "operands": [
                                    {"role": "minuend", "period_type": "YTD-H1",
                                     "fiscal_period": "Q2", "end": "2026-06-30",
                                     "value": 250.0, "accession_number": "accn-h1",
                                     "revision_type": "none"},
                                    {"role": "subtrahend", "period_type": "Q",
                                     "fiscal_period": "Q1", "end": "2026-03-31",
                                     "value": 100.0, "accession_number": "accn-q1",
                                     "revision_type": "none"},
                                ],
                            },
                        ),
                    ]
                }
            )
        )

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


class _FakeBackend(unittest.TestCase):
    """Shared fixture: a two-company backend tree, with sync_data.ROOT
    pointed at it, mirroring MultiCompanyFrontendTests above."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp_path = Path(self._tmp.name)

        self.dest_root = tmp_path / "dest"
        self.backend_root = tmp_path / "backend"
        for sub in ("company", "take", "insights", "calculated", "synthesis", "read",
                    "cross_context", "diff", "valuation", "normalized"):
            (self.backend_root / "data" / sub).mkdir(parents=True)

        for ticker, cik in (("WITH", 111), ("WITHOUT", 222)):
            d = self.backend_root / "data"
            (d / "company" / f"{ticker}_company.json").write_text(
                json.dumps({"ticker": ticker, "name": ticker, "cik": cik}))
            for sub, payload in (("take", {}), ("insights", []), ("calculated", {}),
                                 ("synthesis", {}), ("read", {}),
                                 ("cross_context", {"FY": [], "Q": []}), ("diff", {})):
                (d / sub / f"{ticker}_{sub}.json").write_text(json.dumps(payload))
            (d / "normalized" / f"{ticker}_normalized.json").write_text(json.dumps({"revenue": []}))
        (self.backend_root / "data" / "valuation" / "WITH_valuation.json").write_text(
            json.dumps({"pe_ratio": []}))
        (self.backend_root / "data" / "valuation" / "WITH_valuation_insights.json").write_text(
            json.dumps([]))

        self._orig_root = sync_data.ROOT
        sync_data.ROOT = self.backend_root
        self.addCleanup(setattr, sync_data, "ROOT", self._orig_root)
        self._orig_prov_root = provenance.ROOT
        provenance.ROOT = self.backend_root
        self.addCleanup(setattr, provenance, "ROOT", self._orig_prov_root)

        self._orig_registry = dict(sync_data.TICKER_TO_CIK)
        sync_data.TICKER_TO_CIK.clear()
        sync_data.TICKER_TO_CIK.update({"WITH": 111, "WITHOUT": 222})
        self.addCleanup(self._restore_registry)

    def _restore_registry(self):
        sync_data.TICKER_TO_CIK.clear()
        sync_data.TICKER_TO_CIK.update(self._orig_registry)

    def _gap_file(self, ticker: str, stage: str, payload) -> None:
        name = {"calculated": "calculated_gaps", "insights": "insights_gaps",
                "take": "take_gaps", "valuation": "valuation_gaps"}[stage]
        (self.backend_root / "data" / stage / f"{ticker}_{name}.json").write_text(
            json.dumps(payload))


class GapsIndexTests(_FakeBackend):
    """S5. The gaps the engine already records, published without being
    reinterpreted."""

    def _payload(self, ticker="WITH"):
        return sync_data.build_gaps_payload(ticker)

    def test_a_flat_stage_file_lands_in_the_level_its_writer_declared(self):
        """NOT inferred from which optional fields a record sets --
        EvidenceGap's docstring forbids that, and the writer already knows."""
        self._gap_file("WITH", "calculated", [{"reason_code": "missing_dependency",
                                               "end": "2024-12-31"}])
        stage = self._payload()["stages"]["calculated"]
        self.assertEqual(len(stage["period_level"]), 1)
        self.assertEqual(stage["topic_level"], [])

    def test_a_topic_level_stage_file_lands_in_topic_level(self):
        self._gap_file("WITH", "insights", [{"reason_code": "insufficient_history",
                                             "topic": "revenue_growth"}])
        stage = self._payload()["stages"]["insights"]
        self.assertEqual(len(stage["topic_level"]), 1)
        self.assertEqual(stage["period_level"], [])

    def test_the_valuation_files_own_buckets_are_carried_through_verbatim(self):
        self._gap_file("WITH", "valuation", {
            "period_level": [{"reason_code": "invalid_metric_condition", "end": "2024-12-31"}],
            "topic_level": [{"reason_code": "insufficient_history", "topic": "pe_valuation"}],
        })
        stage = self._payload()["stages"]["valuation"]
        self.assertEqual(stage["period_level"][0]["end"], "2024-12-31")
        self.assertEqual(stage["topic_level"][0]["topic"], "pe_valuation")

    def test_a_record_is_copied_field_for_field_without_reinterpretation(self):
        record = {"metric": "pe_ratio", "period_type": "Q", "reason_code": "invalid_metric_condition",
                  "detail": "TTM diluted EPS is negative (-0.82); P/E undefined",
                  "period_label": "Q 2018-12-31", "end": "2018-12-31",
                  "condition": "non_positive_ttm_eps", "observed_value": -0.82}
        self._gap_file("WITH", "valuation", {"period_level": [record], "topic_level": []})
        self.assertEqual(self._payload()["stages"]["valuation"]["period_level"][0], record)

    def test_an_absent_stage_is_recorded_as_absent_not_as_empty(self):
        """"recorded no gaps" and "never ran" are different facts."""
        stage = self._payload()["stages"]["calculated"]
        self.assertFalse(stage["present"])
        self.assertEqual(stage["period_level"], [])

    def test_a_present_but_empty_stage_is_recorded_as_present(self):
        self._gap_file("WITH", "calculated", [])
        stage = self._payload()["stages"]["calculated"]
        self.assertTrue(stage["present"])
        self.assertEqual(stage["period_level"], [])

    def test_a_stage_file_of_the_wrong_shape_is_refused_not_coerced(self):
        self._gap_file("WITH", "calculated", {"unexpected": "dict"})
        with self.assertRaises(ValueError):
            self._payload()

    def test_the_file_is_written_even_when_every_stage_is_empty(self):
        # Same reasoning as sync_derivations: a missing file and an empty
        # one mean different things to a fetch.
        sync_data.publish(["WITH"], self.dest_root)
        written = json.loads((self.dest_root / "WITH" / sync_data.GAPS_FILE).read_text())
        self.assertEqual(written["schema"], 1)
        self.assertEqual(set(written["stages"]), {"calculated", "insights", "take", "valuation"})

    def test_every_stage_in_the_registry_appears_in_the_payload(self):
        declared = {directory for directory, _s, _l in sync_data.GAP_SOURCES}
        self.assertEqual(set(self._payload()["stages"]), declared)


class TickerManifestTests(_FakeBackend):
    """S4a, at the publication boundary."""

    def test_publishing_stamps_every_ticker(self):
        sync_data.publish(["WITH", "WITHOUT"], self.dest_root)
        for ticker in ("WITH", "WITHOUT"):
            manifest = json.loads(
                (self.dest_root / ticker / provenance.MANIFEST_FILE).read_text())
            self.assertEqual(manifest["ticker"], ticker)
            self.assertIn("engine", manifest)
            self.assertIn("parameters", manifest)
            self.assertIn("runtime", manifest)

    def test_the_manifest_hashes_match_the_files_actually_written(self):
        sync_data.publish(["WITH"], self.dest_root)
        manifest = json.loads((self.dest_root / "WITH" / provenance.MANIFEST_FILE).read_text())
        for artifact in manifest["artifacts"]:
            path = self.dest_root / "WITH" / artifact["name"]
            self.assertEqual(provenance.sha256_of(path), artifact["sha256"])

    def test_a_publication_record_lists_every_registered_ticker(self):
        sync_data.publish(["WITH"], self.dest_root)
        record = json.loads((self.dest_root / provenance.PUBLICATION_FILE).read_text())
        self.assertEqual({t["ticker"] for t in record["tickers"]}, {"WITH", "WITHOUT"})

    def test_a_ticker_never_synced_is_listed_as_absent_in_the_publication_record(self):
        """What makes a PARTIAL publication detectable: WITH's own manifest
        is internally consistent while the tree holds no WITHOUT at all."""
        sync_data.publish(["WITH"], self.dest_root)
        record = json.loads((self.dest_root / provenance.PUBLICATION_FILE).read_text())
        by_ticker = {t["ticker"]: t for t in record["tickers"]}
        self.assertTrue(by_ticker["WITH"]["present"])
        self.assertFalse(by_ticker["WITHOUT"]["present"])

    def test_the_validation_block_counts_the_published_outputs(self):
        (self.backend_root / "data" / "valuation" / "WITH_valuation.json").write_text(
            json.dumps({"pe_ratio": [{
                "metric": "pe_ratio", "label": "P/E", "period_type": "FY",
                "fiscal_year": 2008, "end": "2008-12-31", "value": 157.7, "unit": "ratio",
                "inputs": [{"metric": "market_price", "period_type": "weekly",
                            "fiscal_year": 2011, "end": "2011-02-25", "value": 66.25}],
            }]}))
        sync_data.publish(["WITH"], self.dest_root)
        manifest = json.loads((self.dest_root / "WITH" / provenance.MANIFEST_FILE).read_text())
        validation = manifest["validation"]
        self.assertEqual(validation["valuation_outputs"], 1)
        # 2008-12-31 priced 2011-02-25 is 786 days -- exactly the MELI
        # output the audit named, and the count a reviewer checks at Gate 2.
        self.assertEqual(validation["stale_price_outputs"], 1)


class AtomicPublicationTests(_FakeBackend):
    """S7. All sixteen tickers, or none of them.

    sync_required raises on the first absent source and main() used to call
    it in a bare loop, so a failure partway left the published tree holding
    two vintages with companies.json still claiming all of them.
    """

    def _snapshot(self, root: Path) -> dict[str, bytes]:
        return {
            str(p.relative_to(root)): p.read_bytes()
            for p in sorted(root.rglob("*")) if p.is_file()
        }

    def test_a_missing_source_leaves_the_destination_byte_identical(self):
        sync_data.publish(["WITH", "WITHOUT"], self.dest_root)
        before = self._snapshot(self.dest_root)

        (self.backend_root / "data" / "calculated" / "WITHOUT_calculated.json").unlink()
        with self.assertRaises(FileNotFoundError):
            sync_data.publish(["WITH", "WITHOUT"], self.dest_root)

        self.assertEqual(self._snapshot(self.dest_root), before)

    def test_the_preflight_names_every_missing_source_not_just_the_first(self):
        (self.backend_root / "data" / "calculated" / "WITH_calculated.json").unlink()
        (self.backend_root / "data" / "take" / "WITHOUT_take.json").unlink()
        problems = sync_data.missing_required_sources(["WITH", "WITHOUT"])
        self.assertEqual(len(problems), 2)
        self.assertTrue(any("WITH:" in p for p in problems))
        self.assertTrue(any("WITHOUT:" in p for p in problems))

    def test_a_failure_midway_through_writing_leaves_the_destination_untouched(self):
        sync_data.publish(["WITH", "WITHOUT"], self.dest_root)
        before = self._snapshot(self.dest_root)

        original = sync_data.sync_derivations
        calls = {"n": 0}

        def fail_on_second(ticker, dest_dir):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("simulated failure partway through")
            return original(ticker, dest_dir)

        sync_data.sync_derivations = fail_on_second
        try:
            with self.assertRaises(RuntimeError):
                sync_data.publish(["WITH", "WITHOUT"], self.dest_root)
        finally:
            sync_data.sync_derivations = original

        self.assertEqual(self._snapshot(self.dest_root), before)

    def test_no_staging_directory_survives_a_failure(self):
        (self.backend_root / "data" / "take" / "WITH_take.json").unlink()
        with self.assertRaises(FileNotFoundError):
            sync_data.publish(["WITH"], self.dest_root)
        staging = self.dest_root.parent / f".{self.dest_root.name}.staging"
        self.assertFalse(staging.exists())

    def test_a_single_ticker_sync_does_not_drop_the_others(self):
        """The staging tree is seeded from the live one, so this keeps the
        pre-existing behaviour of write_manifest."""
        sync_data.publish(["WITH", "WITHOUT"], self.dest_root)
        sync_data.publish(["WITH"], self.dest_root)
        self.assertTrue((self.dest_root / "WITHOUT" / "company.json").exists())
        companies = json.loads((self.dest_root / "companies.json").read_text())
        self.assertEqual({c["ticker"] for c in companies}, {"WITH", "WITHOUT"})

    def test_a_successful_publication_replaces_every_requested_ticker(self):
        sync_data.publish(["WITH", "WITHOUT"], self.dest_root)
        (self.backend_root / "data" / "take" / "WITH_take.json").write_text(
            json.dumps({"changed": True}))
        sync_data.publish(["WITH", "WITHOUT"], self.dest_root)
        self.assertEqual(
            json.loads((self.dest_root / "WITH" / "take.json").read_text()),
            {"changed": True},
        )

    def test_no_previous_directory_is_left_behind_after_success(self):
        sync_data.publish(["WITH"], self.dest_root)
        sync_data.publish(["WITH"], self.dest_root)
        previous = self.dest_root.parent / f".{self.dest_root.name}.previous"
        self.assertFalse(previous.exists())


if __name__ == "__main__":
    unittest.main()


class DerivationIndexTests(unittest.TestCase):
    """Milestone 15.8: the generated derivations.json slice."""

    def test_reported_facts_are_excluded(self):
        payload = sync_data.build_derivation_index(
            {"revenue": [_fact("revenue", "2026-03-31", 100.0, derivation=None)]}
        )
        self.assertEqual(payload, {"count": 0, "by_fact": {}})

    def test_empty_index_is_still_a_payload(self):
        # A missing file and an empty index mean different things to a
        # fetch. Only one of them is ever true.
        payload = sync_data.build_derivation_index({"revenue": []})
        self.assertEqual(payload["count"], 0)
        self.assertIn("by_fact", payload)

    def test_derived_fact_is_indexed_with_its_arithmetic(self):
        d = {
            "method": "ytd_subtraction",
            "operands": [
                {"role": "minuend", "period_type": "YTD-H1", "fiscal_period": "Q2",
                 "end": "2026-06-30", "value": 250.0, "accession_number": "a",
                 "revision_type": "none"},
                {"role": "subtrahend", "period_type": "Q", "fiscal_period": "Q1",
                 "end": "2026-03-31", "value": 100.0, "accession_number": "b",
                 "revision_type": "none"},
            ],
        }
        payload = sync_data.build_derivation_index(
            {"revenue": [_fact("revenue", "2026-06-30", 150.0, derivation=d)]}
        )
        self.assertEqual(payload["count"], 1)
        entry = payload["by_fact"]["revenue|Q|2026-06-30"]
        self.assertEqual(entry["method"], "ytd_subtraction")
        self.assertEqual(entry["value"], 150.0)
        # The popover must be renderable from this entry alone.
        ops = {o["role"]: o for o in entry["operands"]}
        self.assertEqual(ops["minuend"]["value"] - ops["subtrahend"]["value"], entry["value"])
        self.assertEqual(ops["minuend"]["accession_number"], "a")

    def test_key_matches_calculated_json_input_identity(self):
        # The frontend joins from CalculationInput (metric, period_type,
        # end) -- if this key ever stops matching that triple, every
        # popover silently finds nothing.
        self.assertEqual(
            sync_data.derivation_key("cash_flow_from_operations", "Q", "2026-06-30"),
            "cash_flow_from_operations|Q|2026-06-30",
        )

    def test_duplicate_derived_fact_raises_rather_than_overwriting(self):
        d = {"method": "ytd_subtraction", "operands": []}
        with self.assertRaises(ValueError):
            sync_data.build_derivation_index(
                {
                    "revenue": [
                        _fact("revenue", "2026-06-30", 150.0, derivation=d),
                        _fact("revenue", "2026-06-30", 999.0, derivation=d),
                    ]
                }
            )

    def test_missing_normalized_source_raises(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            orig = sync_data.ROOT
            sync_data.ROOT = Path(tmp)
            try:
                with self.assertRaises(FileNotFoundError):
                    sync_data.sync_derivations("NOPE", Path(tmp))
            finally:
                sync_data.ROOT = orig
