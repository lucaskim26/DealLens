#!/usr/bin/env python3
"""Take a verifiable copy of the generated trees before a pipeline run, and
put it back if the run goes wrong.

WHY NOT JUST `git checkout -- data/`
------------------------------------
Both generated trees are tracked (data/ is 320 files and 98 MB,
frontend/public/data/ is 177 files and 12 MB), so git CAN restore them. It
is still the wrong mechanism to rely on:

  * `git checkout --` discards any uncommitted change without asking,
    including work that has nothing to do with the pipeline run. The
    operator must decide that, not a rollback script.
  * It restores to the last COMMIT, not to the state the run actually
    started from. Those differ the moment anything was generated and not
    yet committed.
  * It proves nothing. A restore that cannot demonstrate it put back
    exactly what was there is a hope, not a rollback.

So this tool keeps its own copy, outside the repository, with a hash
manifest, and `restore` verifies itself before reporting success. Git
remains a second line of defence, not the mechanism.

    create    refuses on a dirty tree; copies both trees out; records HEAD,
              input hashes and a sha256 for every file
    verify    re-hashes the live trees against a restore point; reports
              every changed, missing and EXTRA path; non-zero on any
              difference
    restore   copies back, then verifies, and fails if the result is not
              byte-identical to what was recorded

WHY `create` REFUSES A DIRTY TREE
---------------------------------
A restore point taken over uncommitted changes would bake them into "the
initial state", and a later `restore` would faithfully put back something
nobody chose. Refusing is not caution for its own sake: the operator is the
only one who knows whether those changes should be kept, and this tool must
not decide for them.

USAGE
-----
    python3 tools/restore_point.py create  --root ~/Documents/DealLens-restore-points
    python3 tools/restore_point.py verify  --point <path>
    python3 tools/restore_point.py restore --point <path>

Exit codes: 0 success, 1 differences found or refused, 2 usage/IO error.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import provenance  # noqa: E402

REPO = Path(__file__).resolve().parent.parent

# The trees a pipeline run writes. Relative to the repository root, and
# restored as whole trees rather than file by file so that a file the run
# ADDED is removed again -- a stray artifact left behind is exactly the
# mixed-vintage condition a rollback has to undo.
GENERATED_TREES = provenance.GENERATED_TREES

# The cached upstream inputs. Hashed into the record so that a later run can
# prove it started from the same bytes: identical engine plus identical
# input hashes must produce identical outputs, and without these the
# distinction between engine drift and input drift is unmeasurable.
INPUT_TREES = ("data/raw", "data/market")

MANIFEST_NAME = "MANIFEST.json"
PAYLOAD_DIR = "payload"

DEFAULT_ROOT = Path.home() / "Documents" / "DealLens-restore-points"


def _git(*args: str) -> str | None:
    try:
        done = subprocess.run(
            ["git", *args], cwd=REPO, capture_output=True, text=True, timeout=30, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def dirty_paths(trees: tuple[str, ...] = GENERATED_TREES) -> list[str]:  # noqa: D401
    """Uncommitted changes inside the generated trees, as git reports them.

    None means git could not answer, which is NOT the same as clean; the
    caller treats it as a refusal, because a restore point whose starting
    state cannot be established is not a restore point.
    """
    out = _git("status", "--porcelain", "--", *trees)
    if out is None:
        return ["<git could not report the status of the generated trees>"]
    return [line.strip() for line in out.splitlines() if line.strip()]


def _files_under(tree: Path) -> list[Path]:
    return sorted(p for p in tree.rglob("*") if p.is_file())


def hash_trees(
    repo: Path | None = None, trees: tuple[str, ...] = GENERATED_TREES
) -> dict[str, str]:
    """path (relative to repo) -> sha256, for every file in every tree.

    `repo` resolves at CALL time, never as a default argument. A default of
    `repo: Path = REPO` captures the module global once at import, so
    reassigning REPO -- which a test must do to avoid operating on the real
    98 MB tree -- would silently have no effect here. That mistake deleted
    both generated trees once; it does not get a second chance.
    """
    repo = repo or REPO
    digests: dict[str, str] = {}
    for tree in trees:
        root = repo / tree
        if not root.exists():
            continue
        for path in _files_under(root):
            digests[path.relative_to(repo).as_posix()] = provenance.sha256_of(path)
    return digests


@dataclass(frozen=True)
class Difference:
    path: str
    kind: str  # "changed" | "missing" | "extra"

    def __str__(self) -> str:
        return f"{self.kind:>8}  {self.path}"


def diff_against(recorded: dict[str, str], live: dict[str, str]) -> list[Difference]:
    """Every way the live trees differ from what was recorded.

    EXTRA counts as a difference. A file the pipeline added is not a
    harmless leftover: the published tree is supposed to be exactly what
    was generated, and an unrecorded file in it is unaccounted-for state.
    """
    differences: list[Difference] = []
    for path, digest in sorted(recorded.items()):
        if path not in live:
            differences.append(Difference(path, "missing"))
        elif live[path] != digest:
            differences.append(Difference(path, "changed"))
    for path in sorted(live):
        if path not in recorded:
            differences.append(Difference(path, "extra"))
    return differences


def create(root: Path, label: str | None = None, force: bool = False) -> Path:
    """Copy the generated trees out and record what they were.

    Refuses on a dirty tree unless `force`, which exists only so the
    operator can make that call deliberately; nothing in this file ever
    passes it on their behalf.
    """
    dirty = dirty_paths()
    if dirty and not force:
        raise RuntimeError(
            "refusing to take a restore point: the generated trees hold "
            "uncommitted changes, and a restore point taken over them would "
            "record somebody's unsaved work as the state to return to.\n  "
            + "\n  ".join(dirty)
            + "\n\nCommit or discard them yourself, or pass --force if you "
            "have decided these changes ARE the state to record."
        )

    commit, engine_dirty = provenance.engine_commit()
    stamp = provenance.now().replace(":", "").replace("-", "")
    name = f"{(commit or 'nocommit')[:12]}-{stamp}" + (f"-{label}" if label else "")
    point = root / name
    if point.exists():
        raise RuntimeError(f"{point} already exists")

    payload = point / PAYLOAD_DIR
    payload.mkdir(parents=True)
    for tree in GENERATED_TREES:
        source = REPO / tree
        if not source.exists():
            continue
        destination = payload / tree
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, destination)

    digests = hash_trees()
    manifest = {
        "schema": 1,
        "created_at": provenance.now(),
        "label": label,
        "repo": str(REPO),
        "engine": {"commit": commit, "dirty": engine_dirty},
        "runtime": provenance.runtime(),
        "generated_trees": list(GENERATED_TREES),
        "dirty_at_creation": dirty,
        "forced": bool(dirty and force),
        "input_hashes": hash_trees(trees=INPUT_TREES),
        "files": digests,
    }
    (point / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2), newline="\n")

    print(f"restore point {point}")
    print(f"  engine {(commit or 'unknown')[:12]}"
          f"{' (dirty)' if engine_dirty else ''}, {len(digests)} files recorded")
    return point


def load_manifest(point: Path) -> dict:
    path = point / MANIFEST_NAME
    if not path.exists():
        raise FileNotFoundError(f"{path} does not exist -- not a restore point")
    manifest = json.loads(path.read_text())
    if manifest.get("schema") != 1:
        raise ValueError(
            f"{path} declares schema {manifest.get('schema')}, which this tool "
            f"does not know how to read; refusing rather than guessing"
        )
    return manifest


def verify(point: Path, repo: Path | None = None) -> list[Difference]:
    repo = repo or REPO
    manifest = load_manifest(point)
    _refuse_foreign_repo(manifest, repo)
    return diff_against(manifest["files"], hash_trees(repo))


def _refuse_foreign_repo(manifest: dict, repo: Path) -> None:
    """A restore point belongs to the repository it was taken from.

    Without this, a point taken from one checkout can be restored over
    another, replacing its generated trees with a stranger's. The manifest
    has always recorded which repository it came from; this is the check
    that makes the record load-bearing.
    """
    recorded = manifest.get("repo")
    if recorded is None:
        raise ValueError(
            "this restore point does not record which repository it came "
            "from; refusing to apply it rather than guessing"
        )
    if Path(recorded).resolve() != Path(repo).resolve():
        raise ValueError(
            f"this restore point was taken from {recorded}, but the target is "
            f"{repo}; refusing to restore one repository's data over another's"
        )


def restore(point: Path, repo: Path | None = None) -> list[Difference]:
    """Put the recorded trees back, then prove it.

    The payload is copied over a REMOVED tree rather than merged into the
    live one, so a file the pipeline added is gone afterwards. The verify
    at the end is not decoration: a restore that cannot show it restored
    the recorded state has not restored anything a reviewer can rely on.
    """
    repo = repo or REPO
    manifest = load_manifest(point)
    _refuse_foreign_repo(manifest, repo)
    payload = point / PAYLOAD_DIR
    if not payload.exists():
        raise FileNotFoundError(f"{payload} does not exist -- restore point has no payload")

    for tree in manifest["generated_trees"]:
        source = payload / tree
        target = repo / tree
        if not source.exists():
            continue
        if target.exists():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, target)

    return diff_against(manifest["files"], hash_trees(repo))


def _report(differences: list[Difference], subject: str) -> int:
    if not differences:
        print(f"{subject}: no differences; the live trees match the restore point exactly")
        return 0
    print(f"{subject}: {len(differences)} difference(s)")
    for difference in differences[:50]:
        print(f"  {difference}")
    if len(differences) > 50:
        print(f"  ... and {len(differences) - 50} more")
    return 1


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    make = sub.add_parser("create", help="copy the generated trees out and record them")
    make.add_argument("--root", type=Path, default=DEFAULT_ROOT,
                      help=f"where restore points live (default {DEFAULT_ROOT})")
    make.add_argument("--label", default=None, help="a name for this point, e.g. run-a")
    make.add_argument("--force", action="store_true",
                      help="record even though the generated trees are dirty; "
                           "only the operator should ever pass this")

    check = sub.add_parser("verify", help="compare the live trees against a restore point")
    check.add_argument("--point", type=Path, required=True)

    back = sub.add_parser("restore", help="put a restore point back, and verify it")
    back.add_argument("--point", type=Path, required=True)

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if args.command == "create":
            create(args.root, label=args.label, force=args.force)
            return 0
        if args.command == "verify":
            return _report(verify(args.point), "verify")
        if args.command == "restore":
            differences = restore(args.point)
            code = _report(differences, "restore")
            if code == 0:
                print("the restore is byte-identical to what was recorded")
            else:
                print("THE RESTORE DID NOT REPRODUCE THE RECORDED STATE -- do not proceed")
            return code
    except (RuntimeError, FileNotFoundError, ValueError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
