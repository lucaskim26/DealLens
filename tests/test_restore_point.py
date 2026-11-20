"""S8: a rollback that can prove it worked.

The tests here are about the three properties that make a restore point
trustworthy, none of which `git checkout -- data/` provides:

  1. It refuses to record a state nobody chose (a dirty tree).
  2. It detects every kind of difference, including a file that was ADDED.
  3. A restore verifies itself, and fails loudly when it did not reproduce
     the recorded state.

Everything here runs on small temporary trees. The rehearsal against the
real 98 MB tree is a separate, gated step: to mean anything it has to
mutate a real artifact, and that is a write to data/.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from tools import restore_point
from tools.restore_point import (
    Difference,
    create,
    diff_against,
    hash_trees,
    load_manifest,
    restore,
    verify,
)


class _FakeRepo(unittest.TestCase):
    """A miniature repository with the same two generated trees."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.repo = self.tmp / "repo"
        self.points = self.tmp / "points"

        self._write("data/valuation/MELI_valuation.json", {"pe_ratio": [{"value": 10.0}]})
        self._write("data/raw/CIK0001099590.json", {"facts": {}})
        self._write("data/market/MELI_prices.json", [{"date": "2020-01-01", "close": 1.0}])
        self._write("frontend/public/data/MELI/valuation.json", {"pe_ratio": []})

        self._orig_repo = restore_point.REPO
        restore_point.REPO = self.repo
        self.addCleanup(setattr, restore_point, "REPO", self._orig_repo)

        # git cannot describe a temp dir, and `create` must not depend on it
        # being able to; each test states the tree's state explicitly.
        self._set_dirty([])

    def _set_dirty(self, lines):
        original = restore_point.dirty_paths
        restore_point.dirty_paths = lambda trees=None: list(lines)
        self.addCleanup(setattr, restore_point, "dirty_paths", original)

    def _write(self, relative: str, payload) -> Path:
        path = self.repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2))
        return path


class CreateTests(_FakeRepo):

    def test_a_clean_tree_is_recorded_with_every_file_hashed(self):
        manifest = load_manifest(create(self.points))
        self.assertEqual(len(manifest["files"]), 4)
        for digest in manifest["files"].values():
            self.assertEqual(len(digest), 64)

    def test_a_dirty_tree_is_refused_and_nothing_is_written(self):
        """The operator is the only one who knows whether uncommitted work
        should be kept, so the tool must not decide for them."""
        self._set_dirty([" M data/valuation/MELI_valuation.json"])
        with self.assertRaises(RuntimeError) as caught:
            create(self.points)
        self.assertIn("uncommitted changes", str(caught.exception))
        self.assertFalse(self.points.exists())

    def test_the_refusal_names_the_dirty_paths(self):
        self._set_dirty([" M data/valuation/MELI_valuation.json",
                         "?? data/valuation/stray.json"])
        with self.assertRaises(RuntimeError) as caught:
            create(self.points)
        self.assertIn("MELI_valuation.json", str(caught.exception))
        self.assertIn("stray.json", str(caught.exception))

    def test_a_dirty_tree_can_be_recorded_deliberately_with_force(self):
        self._set_dirty([" M data/valuation/MELI_valuation.json"])
        manifest = load_manifest(create(self.points, force=True))
        self.assertTrue(manifest["forced"])
        self.assertEqual(len(manifest["dirty_at_creation"]), 1)

    def test_a_tree_git_cannot_describe_is_treated_as_unrecordable(self):
        """Unknown is not clean: a restore point whose starting state
        cannot be established is not a restore point."""
        self._set_dirty(["<git could not report the status of the generated trees>"])
        with self.assertRaises(RuntimeError):
            create(self.points)

    def test_input_hashes_are_recorded_so_later_runs_can_be_compared(self):
        """Same engine plus same input hashes must mean identical outputs.
        Without these, engine drift and input drift are indistinguishable."""
        manifest = load_manifest(create(self.points))
        self.assertIn("data/raw/CIK0001099590.json", manifest["input_hashes"])
        self.assertIn("data/market/MELI_prices.json", manifest["input_hashes"])

    def test_the_payload_holds_a_real_copy_not_just_hashes(self):
        point = create(self.points)
        copied = point / "payload" / "data" / "valuation" / "MELI_valuation.json"
        self.assertTrue(copied.exists())
        self.assertEqual(json.loads(copied.read_text())["pe_ratio"][0]["value"], 10.0)

    def test_two_points_do_not_collide(self):
        self.assertNotEqual(
            create(self.points, label="run-a"), create(self.points, label="run-b")
        )


class DiffTests(unittest.TestCase):

    def test_a_changed_file_is_reported(self):
        self.assertEqual(diff_against({"a": "x"}, {"a": "y"}), [Difference("a", "changed")])

    def test_a_deleted_file_is_reported(self):
        self.assertEqual(diff_against({"a": "x"}, {}), [Difference("a", "missing")])

    def test_an_added_file_is_reported(self):
        """A file the pipeline added is unaccounted-for state in a tree
        that is supposed to be exactly what was generated."""
        self.assertEqual(diff_against({}, {"a": "x"}), [Difference("a", "extra")])

    def test_identical_trees_report_nothing(self):
        self.assertEqual(diff_against({"a": "x"}, {"a": "x"}), [])

    def test_all_three_kinds_are_reported_together(self):
        differences = diff_against(
            {"same": "1", "changed": "1", "gone": "1"},
            {"same": "1", "changed": "2", "new": "1"},
        )
        self.assertEqual(
            {(d.path, d.kind) for d in differences},
            {("changed", "changed"), ("gone", "missing"), ("new", "extra")},
        )


class VerifyTests(_FakeRepo):

    def test_an_untouched_tree_verifies(self):
        self.assertEqual(verify(create(self.points), self.repo), [])

    def test_a_changed_byte_is_detected_and_named(self):
        point = create(self.points)
        self._write("data/valuation/MELI_valuation.json", {"pe_ratio": [{"value": 99.0}]})
        differences = verify(point, self.repo)
        self.assertEqual(len(differences), 1)
        self.assertEqual(differences[0].kind, "changed")
        self.assertIn("MELI_valuation.json", differences[0].path)

    def test_a_deleted_file_is_detected(self):
        point = create(self.points)
        (self.repo / "frontend" / "public" / "data" / "MELI" / "valuation.json").unlink()
        self.assertEqual([d.kind for d in verify(point, self.repo)], ["missing"])

    def test_an_added_file_is_detected(self):
        point = create(self.points)
        self._write("data/valuation/SURPRISE_valuation.json", {})
        self.assertEqual([d.kind for d in verify(point, self.repo)], ["extra"])

    def test_a_directory_that_is_not_a_restore_point_is_refused(self):
        (self.tmp / "notapoint").mkdir()
        with self.assertRaises(FileNotFoundError):
            verify(self.tmp / "notapoint", self.repo)

    def test_an_unknown_schema_is_refused_rather_than_guessed_at(self):
        point = create(self.points)
        manifest = json.loads((point / "MANIFEST.json").read_text())
        manifest["schema"] = 99
        (point / "MANIFEST.json").write_text(json.dumps(manifest))
        with self.assertRaises(ValueError):
            verify(point, self.repo)


class RestoreTests(_FakeRepo):

    def test_a_restore_reproduces_the_recorded_state_exactly(self):
        point = create(self.points)
        before = hash_trees(self.repo)
        self._write("data/valuation/MELI_valuation.json", {"pe_ratio": [{"value": 99.0}]})
        self.assertEqual(restore(point, self.repo), [])
        self.assertEqual(hash_trees(self.repo), before)

    def test_three_mutations_are_all_undone(self):
        point = create(self.points)
        before = hash_trees(self.repo)
        self._write("data/valuation/MELI_valuation.json", {"changed": True})
        (self.repo / "frontend" / "public" / "data" / "MELI" / "valuation.json").unlink()
        self._write("data/valuation/EXTRA_valuation.json", {})
        self.assertEqual(restore(point, self.repo), [])
        self.assertEqual(hash_trees(self.repo), before)

    def test_a_file_the_run_added_is_removed_by_the_restore(self):
        """Merging the payload in would leave it behind, which is the
        mixed-vintage condition the rollback exists to undo."""
        point = create(self.points)
        self._write("data/valuation/STRAY_valuation.json", {})
        restore(point, self.repo)
        self.assertFalse((self.repo / "data" / "valuation" / "STRAY_valuation.json").exists())

    def test_a_restore_whose_payload_was_corrupted_reports_differences(self):
        """A restore that cannot show it reproduced the recorded state has
        not restored anything a reviewer can rely on."""
        point = create(self.points)
        corrupt = point / "payload" / "data" / "valuation" / "MELI_valuation.json"
        corrupt.write_text(json.dumps({"tampered": True}))
        self.assertEqual([d.kind for d in restore(point, self.repo)], ["changed"])

    def test_a_restore_point_with_no_payload_is_refused(self):
        point = create(self.points)
        shutil.rmtree(point / "payload")
        with self.assertRaises(FileNotFoundError):
            restore(point, self.repo)


class RepoResolutionTests(_FakeRepo):
    """THE REGRESSION THAT COST BOTH GENERATED TREES.

    `verify` and `restore` were written as `def f(point, repo=REPO)`. A
    default argument is evaluated once, at import, so reassigning
    restore_point.REPO -- which every test here must do to stay off the
    real 98 MB tree -- never reached them. The CLI test for `restore` then
    ran against the actual repository and replaced data/ and
    frontend/public/data/ with a four-file fixture.

    Two independent guards now exist, and both are tested: `repo` resolves
    at call time, and a restore point refuses a repository it was not taken
    from.
    """

    def test_hash_trees_follows_a_reassigned_repo(self):
        digests = hash_trees()
        self.assertTrue(digests)
        for path in digests:
            self.assertFalse(path.startswith("/"))
        self.assertIn("data/valuation/MELI_valuation.json", digests)
        # Four files, which is the fixture -- not the hundreds in the real tree.
        self.assertEqual(len(digests), 4)

    def test_verify_with_no_repo_argument_uses_the_current_module_global(self):
        point = create(self.points)
        self.assertEqual(verify(point), [])

    def test_restore_with_no_repo_argument_uses_the_current_module_global(self):
        point = create(self.points)
        self._write("data/valuation/MELI_valuation.json", {"pe_ratio": [{"value": 1.0}]})
        self.assertEqual(restore(point), [])

    def test_a_restore_point_refuses_a_repository_it_was_not_taken_from(self):
        point = create(self.points)
        other = self.tmp / "other-checkout"
        (other / "data").mkdir(parents=True)
        with self.assertRaises(ValueError) as caught:
            restore(point, other)
        self.assertIn("refusing to restore", str(caught.exception))

    def test_the_foreign_repo_guard_leaves_the_target_untouched(self):
        point = create(self.points)
        other = self.tmp / "other-checkout"
        (other / "data" / "valuation").mkdir(parents=True)
        victim = other / "data" / "valuation" / "KEEP.json"
        victim.write_text('{"keep": true}')
        with self.assertRaises(ValueError):
            restore(point, other)
        self.assertEqual(json.loads(victim.read_text()), {"keep": True})

    def test_a_point_that_records_no_repository_is_refused(self):
        point = create(self.points)
        manifest = json.loads((point / "MANIFEST.json").read_text())
        del manifest["repo"]
        (point / "MANIFEST.json").write_text(json.dumps(manifest))
        with self.assertRaises(ValueError):
            verify(point, self.repo)


class CliTests(_FakeRepo):

    def test_verify_exits_zero_on_a_matching_tree(self):
        point = create(self.points)
        self.assertEqual(restore_point.main(["verify", "--point", str(point)]), 0)

    def test_verify_exits_one_on_a_difference(self):
        point = create(self.points)
        self._write("data/valuation/MELI_valuation.json", {"pe_ratio": [{"value": 1.0}]})
        self.assertEqual(restore_point.main(["verify", "--point", str(point)]), 1)

    def test_restore_exits_zero_and_leaves_the_tree_verified(self):
        point = create(self.points)
        self._write("data/valuation/MELI_valuation.json", {"pe_ratio": [{"value": 1.0}]})
        self.assertEqual(restore_point.main(["restore", "--point", str(point)]), 0)

    def test_create_exits_two_when_it_refuses(self):
        self._set_dirty([" M data/valuation/MELI_valuation.json"])
        self.assertEqual(restore_point.main(["create", "--root", str(self.points)]), 2)

    def test_a_missing_restore_point_exits_two(self):
        self.assertEqual(restore_point.main(["verify", "--point", str(self.tmp / "nope")]), 2)


if __name__ == "__main__":
    unittest.main()
