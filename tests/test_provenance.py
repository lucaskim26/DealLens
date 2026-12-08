"""S4a: the provenance record must be true, and must stay true.

Two kinds of test live here.

The first kind checks that what is recorded matches what the engine
actually uses. A registry that restated its numbers by hand would be free
to drift, and a provenance record that lies is worse than none: it makes a
wrong figure look audited.

The second kind is the drift guard -- an AST walk over src/ that fails when
a module-level numeric constant is neither registered nor explicitly
excused. Without it the registry rots the first time somebody adds a
threshold, and nothing says so.
"""

from __future__ import annotations

import ast
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src import provenance
from src.provenance import (
    ARTIFACT_SCHEMA,
    MANIFEST_SCHEMA,
    PARAMETERS,
    UNREGISTERED_PARAMETERS,
    InputSource,
    build_manifest,
    build_publication,
    engine_commit,
    runtime,
    sha256_of,
    validation_summary,
)

SRC = Path(__file__).parent.parent / "src"

# Modules whose constants are provenance. Everything in src/ that decides
# a threshold should be here; a module added later and left out would be
# invisible to the drift guard, so the guard walks the directory instead of
# this list and uses it only to resolve names.
_IGNORED_MODULES = {"__init__"}


class ParameterRegistryTests(unittest.TestCase):
    """Every registered value is the one the engine will use, because it
    was imported rather than retyped."""

    def test_each_registered_value_equals_its_modules_constant(self):
        import importlib

        for dotted, recorded in PARAMETERS.items():
            module_name, attribute = dotted.rsplit(".", 1)
            module = importlib.import_module(f"src.{module_name}")
            self.assertEqual(
                getattr(module, attribute), recorded,
                f"{dotted} recorded as {recorded} but the module says "
                f"{getattr(module, attribute)} -- the registry has drifted",
            )

    def test_every_registered_name_resolves(self):
        import importlib

        for dotted in PARAMETERS:
            module_name, attribute = dotted.rsplit(".", 1)
            module = importlib.import_module(f"src.{module_name}")
            self.assertTrue(
                hasattr(module, attribute),
                f"{dotted} is registered but does not exist",
            )

    def test_every_excused_name_has_a_reason(self):
        for dotted, reason in UNREGISTERED_PARAMETERS.items():
            self.assertTrue(
                reason.strip(),
                f"{dotted} is excused from the registry with no reason given",
            )

    def test_the_two_registries_do_not_overlap(self):
        self.assertEqual(set(PARAMETERS) & set(UNREGISTERED_PARAMETERS), set())


class ParameterDriftGuardTests(unittest.TestCase):
    """THE TEST THAT KEEPS THE REGISTRY HONEST NEXT YEAR.

    A parameter added to the engine and not registered here would be
    silently absent from every manifest, which would make two runs that
    differ because of it look identical in their provenance. This walks the
    source rather than trusting anybody to remember.
    """

    @staticmethod
    def _module_level_numeric_constants() -> dict[str, float | int]:
        found: dict[str, float | int] = {}
        for path in sorted(SRC.glob("*.py")):
            module = path.stem
            if module in _IGNORED_MODULES:
                continue
            tree = ast.parse(path.read_text())
            for node in tree.body:  # module level only, never inside a def
                if not isinstance(node, ast.Assign):
                    continue
                if not isinstance(node.value, ast.Constant):
                    continue
                if not isinstance(node.value.value, (int, float)):
                    continue
                if isinstance(node.value.value, bool):
                    continue
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        found[f"{module}.{target.id}"] = node.value.value
        return found

    def test_no_engine_parameter_is_left_unstamped(self):
        found = self._module_level_numeric_constants()
        unaccounted = sorted(
            name for name in found
            if name not in PARAMETERS and name not in UNREGISTERED_PARAMETERS
        )
        self.assertEqual(
            unaccounted, [],
            "these module-level constants are neither recorded in "
            "provenance.PARAMETERS nor excused in UNREGISTERED_PARAMETERS:\n  "
            + "\n  ".join(unaccounted)
            + "\nRegister each one, or excuse it with a reason.",
        )

    def test_the_guard_can_actually_see_a_known_parameter(self):
        """A guard that finds nothing would pass vacuously forever."""
        found = self._module_level_numeric_constants()
        self.assertIn("price_vintage.PRICE_VINTAGE_MAX_DAYS", found)
        self.assertIn("context.TRAILING_WINDOW", found)
        self.assertGreaterEqual(len(found), len(PARAMETERS))


class EngineCommitTests(unittest.TestCase):

    def test_a_commit_is_reported_with_its_dirty_state(self):
        commit, dirty = engine_commit()
        # In this repository git answers; in an exported tarball it would
        # not, and that path is covered below.
        if commit is not None:
            self.assertEqual(len(commit), 40)
        self.assertIsInstance(dirty, bool)

    def test_an_unknown_commit_is_never_reported_as_clean(self):
        """`dirty` means "this commit cannot be trusted to describe the
        code that ran". No commit at all is the strongest form of that."""
        original = provenance._git
        provenance._git = lambda *args: None
        try:
            commit, dirty = engine_commit()
        finally:
            provenance._git = original
        self.assertIsNone(commit)
        self.assertTrue(dirty)

    def test_a_clean_tree_reports_not_dirty(self):
        original = provenance._git

        def fake(*args):
            if args[0] == "rev-parse":
                return "a" * 40
            return ""  # empty porcelain status

        provenance._git = fake
        try:
            commit, dirty = engine_commit()
        finally:
            provenance._git = original
        self.assertEqual(commit, "a" * 40)
        self.assertFalse(dirty)


    def test_a_status_git_cannot_answer_is_never_reported_as_clean(self):
        original = provenance._git

        def fake(*args):
            return "a" * 40 if args[0] == "rev-parse" else None

        provenance._git = fake
        try:
            commit, dirty = engine_commit()
        finally:
            provenance._git = original
        self.assertEqual(commit, "a" * 40)
        self.assertTrue(dirty)

    def test_the_generated_trees_do_not_make_the_engine_dirty(self):
        """Every pipeline stage rewrites data/; if that counted, no stamp
        after the first stage could ever be clean."""
        original = provenance._git
        seen = []

        def fake(*args):
            seen.append(args)
            return "a" * 40 if args[0] == "rev-parse" else ""

        provenance._git = fake
        try:
            engine_commit()
        finally:
            provenance._git = original
        status_args = next(a for a in seen if a[0] == "status")
        for tree in provenance.GENERATED_TREES:
            self.assertIn(f":(exclude){tree}", status_args)

class RuntimeTests(unittest.TestCase):

    def test_the_runtime_block_is_populated(self):
        block = runtime()
        self.assertTrue(block["python"])
        self.assertTrue(block["implementation"])
        self.assertTrue(block["platform"])
        self.assertIn("certifi", block)

    def test_a_missing_certifi_records_none_rather_than_failing(self):
        """requirements.txt calls certifi optional, so its absence is a
        normal state and must not break the stamp."""
        import builtins

        real_import = builtins.__import__

        def refuse_certifi(name, *args, **kwargs):
            if name == "certifi":
                raise ImportError("not installed")
            return real_import(name, *args, **kwargs)

        builtins.__import__ = refuse_certifi
        try:
            self.assertIsNone(runtime()["certifi"])
        finally:
            builtins.__import__ = real_import


class HashTests(unittest.TestCase):

    def test_the_hash_is_of_the_bytes_on_disk(self):
        import hashlib

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.json"
            payload = b'{"a": 1}'
            path.write_bytes(payload)
            self.assertEqual(sha256_of(path), hashlib.sha256(payload).hexdigest())

    def test_two_files_differing_by_one_byte_hash_differently(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            a.write_bytes(b'{"v": 1.0}')
            b.write_bytes(b'{"v": 1.1}')
            self.assertNotEqual(sha256_of(a), sha256_of(b))


class InputSourceTests(unittest.TestCase):

    def test_a_present_input_records_its_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "raw.json"
            path.write_text("{}")
            # Relative-to-ROOT only works inside the repo; point ROOT at
            # the temp dir for this assertion.
            original = provenance.ROOT
            provenance.ROOT = Path(tmp)
            try:
                record = InputSource(role="sec", path=path, provider="p").to_dict()
            finally:
                provenance.ROOT = original
            self.assertTrue(record["present"])
            self.assertEqual(len(record["sha256"]), 64)

    def test_an_absent_input_is_recorded_as_absent_not_omitted(self):
        """A missing input is part of what produced the artifact, so it is
        reported rather than left out of the record."""
        record = InputSource(
            role="market", path=Path("/nonexistent/x.json"), provider="alpha_vantage"
        ).to_dict()
        self.assertFalse(record["present"])
        self.assertIsNone(record["sha256"])
        self.assertEqual(record["provider"], "alpha_vantage")


def _write(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2))


def _valuation_row(*, metric="pe_ratio", end="2024-12-31", price_date="2025-02-01",
                   value=10.0, flags=None):
    row = {
        "metric": metric, "label": "P/E", "period_type": "FY", "fiscal_year": 2024,
        "end": end, "value": value, "unit": "ratio",
        "inputs": [{"metric": "market_price", "period_type": "weekly",
                    "fiscal_year": 2025, "end": price_date, "value": 100.0}],
    }
    if flags is not None:
        row["provenance_flags"] = flags
    return row


class ValidationSummaryTests(unittest.TestCase):
    """The counts a reviewer checks at Gate 2, computed from the bytes being
    published rather than from a pipeline log describing some other run."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name) / "MELI"
        self.dir.mkdir(parents=True)

    def test_a_clean_tree_reports_zero_stale_outputs(self):
        _write(self.dir / "valuation.json",
               {"pe_ratio": [_valuation_row(end="2024-12-31", price_date="2025-02-01")]})
        summary = validation_summary(self.dir)
        self.assertEqual(summary["valuation_outputs"], 1)
        self.assertEqual(summary["stale_price_outputs"], 0)

    def test_a_stale_price_is_counted(self):
        """0 is expected by construction -- valuation.py refuses a stale
        price before emitting -- so a non-zero count means the guard did
        not run. Counted from the output for exactly that reason."""
        _write(self.dir / "valuation.json",
               {"pe_ratio": [_valuation_row(end="2008-12-31", price_date="2011-02-25")]})
        self.assertEqual(validation_summary(self.dir)["stale_price_outputs"], 1)

    def test_exactly_the_threshold_is_not_counted_as_stale(self):
        _write(self.dir / "valuation.json",
               {"pe_ratio": [_valuation_row(end="2020-01-01", price_date="2020-06-29")]})
        self.assertEqual(validation_summary(self.dir)["stale_price_outputs"], 0)

    def test_a_duplicated_period_key_is_counted(self):
        _write(self.dir / "valuation.json", {"pe_ratio": [
            _valuation_row(value=10.0), _valuation_row(value=20.0)
        ]})
        self.assertEqual(validation_summary(self.dir)["duplicate_period_keys"], 1)

    def test_provenance_flagged_outputs_are_counted(self):
        _write(self.dir / "valuation.json", {"pe_ratio": [
            _valuation_row(flags=["restated_value_pre_restatement_price"]),
            _valuation_row(end="2023-12-31", flags=[]),
        ]})
        self.assertEqual(validation_summary(self.dir)["provenance_flagged_outputs"], 1)

    def test_gap_counts_are_grouped_by_reason_code(self):
        _write(self.dir / "gaps.json", {"schema": 1, "stages": {
            "calculated": {"period_level": [
                {"reason_code": "missing_dependency"},
                {"reason_code": "missing_dependency"},
                {"reason_code": "source_data_missing"},
            ], "topic_level": []},
            "valuation": {"period_level": [
                {"reason_code": "invalid_metric_condition"}], "topic_level": [
                {"reason_code": "insufficient_history"}]},
        }})
        counts = validation_summary(self.dir)["gap_counts_by_reason_code"]
        self.assertEqual(counts["missing_dependency"], 2)
        self.assertEqual(counts["source_data_missing"], 1)
        self.assertEqual(counts["invalid_metric_condition"], 1)
        self.assertEqual(counts["insufficient_history"], 1)

    def test_a_ticker_with_no_valuation_reports_zeros_not_an_error(self):
        summary = validation_summary(self.dir)
        self.assertEqual(summary["valuation_outputs"], 0)
        self.assertEqual(summary["gap_counts_by_reason_code"], {})


class ManifestTests(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.dir = self.root / "MELI"
        self.dir.mkdir(parents=True)
        _write(self.dir / "calculated.json", {"gross_margin": []})
        _write(self.dir / "valuation.json", {"pe_ratio": [_valuation_row()]})

    def test_a_manifest_carries_every_required_block(self):
        manifest = build_manifest("MELI", self.dir, [], validation_summary(self.dir))
        for key in ("schema", "ticker", "generated_at", "engine", "runtime",
                    "parameters", "artifact_schema", "inputs", "artifacts", "validation"):
            self.assertIn(key, manifest)
        self.assertEqual(manifest["schema"], MANIFEST_SCHEMA)
        self.assertEqual(manifest["ticker"], "MELI")

    def test_every_published_artifact_is_hashed(self):
        manifest = build_manifest("MELI", self.dir, [], {})
        names = {a["name"] for a in manifest["artifacts"]}
        self.assertEqual(names, {"calculated.json", "valuation.json"})
        for artifact in manifest["artifacts"]:
            self.assertEqual(len(artifact["sha256"]), 64)
            self.assertGreater(artifact["bytes"], 0)

    def test_the_manifest_does_not_hash_itself(self):
        (self.dir / "manifest.json").write_text("{}")
        manifest = build_manifest("MELI", self.dir, [], {})
        self.assertNotIn("manifest.json", {a["name"] for a in manifest["artifacts"]})

    def test_each_artifact_records_its_schema_version(self):
        manifest = build_manifest("MELI", self.dir, [], {})
        by_name = {a["name"]: a for a in manifest["artifacts"]}
        self.assertEqual(by_name["valuation.json"]["schema"], ARTIFACT_SCHEMA["valuation.json"])

    def test_an_unknown_artifact_name_records_a_null_schema_rather_than_guessing(self):
        _write(self.dir / "surprise.json", {})
        manifest = build_manifest("MELI", self.dir, [], {})
        by_name = {a["name"]: a for a in manifest["artifacts"]}
        self.assertIsNone(by_name["surprise.json"]["schema"])

    def test_the_manifest_round_trips_through_json_unchanged(self):
        manifest = build_manifest("MELI", self.dir, [], validation_summary(self.dir))
        self.assertEqual(json.loads(json.dumps(manifest)), manifest)

    def test_every_artifact_schema_entry_is_a_published_filename(self):
        for name in ARTIFACT_SCHEMA:
            self.assertTrue(name.endswith(".json"), name)


class PublicationTests(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def _ticker(self, ticker: str, with_manifest: bool = True) -> None:
        d = self.root / ticker
        d.mkdir(parents=True)
        _write(d / "calculated.json", {})
        if with_manifest:
            _write(d / provenance.MANIFEST_FILE, build_manifest(ticker, d, [], {}))

    def test_each_ticker_manifest_is_hashed(self):
        self._ticker("MELI")
        record = build_publication(self.root, ["MELI"])
        entry = record["tickers"][0]
        self.assertTrue(entry["present"])
        self.assertEqual(len(entry["manifest_sha256"]), 64)

    def test_a_ticker_with_no_manifest_is_recorded_as_absent(self):
        """This is what makes a PARTIAL publication detectable: each synced
        ticker's own manifest is internally consistent, so only the root
        record can show that one is missing."""
        self._ticker("MELI")
        self._ticker("AAPL", with_manifest=False)
        record = build_publication(self.root, ["MELI", "AAPL"])
        by_ticker = {t["ticker"]: t for t in record["tickers"]}
        self.assertTrue(by_ticker["MELI"]["present"])
        self.assertFalse(by_ticker["AAPL"]["present"])
        self.assertIsNone(by_ticker["AAPL"]["manifest_sha256"])

    def test_a_ticker_never_synced_at_all_is_still_listed(self):
        record = build_publication(self.root, ["GONE"])
        self.assertEqual(record["tickers"][0]["ticker"], "GONE")
        self.assertFalse(record["tickers"][0]["present"])

    def test_the_publication_record_carries_the_engine_and_schema(self):
        self._ticker("MELI")
        record = build_publication(self.root, ["MELI"])
        self.assertEqual(record["schema"], MANIFEST_SCHEMA)
        self.assertIn("engine", record)
        self.assertIn("published_at", record)


if __name__ == "__main__":
    unittest.main()
