"""What produced an artifact, recorded so that a stale one cannot pass as
current.

THE DEFECT THIS CLOSES
----------------------
The valuation figures the frontend served were generated on 2 Sep. Five
integrity milestones (M15.9-M15.12.1) landed between 10 and 30 Sep and were
never republished, so roughly one output in five was withdrawn, revalued or
stale-priced by the engine already committed. Nothing on disk said so. The
only evidence of an artifact's vintage was its mtime, which is not
provenance: it survives a copy, a checkout and a touch.

The fix is not a better habit. It is a record every artifact carries, and a
check that fails a build when the record and the build disagree.

WHAT IS RECORDED, AND WHY EACH PIECE
------------------------------------
engine      The commit that computed the artifact, plus whether the tree
            was dirty. A dirty tree is RECORDED, never refused: refusing
            would block ordinary development syncs. Publication gates on it
            separately.

inputs      sha256 of the source bytes -- the cached SEC filings and the
            cached price series. This is what makes the distinction the
            whole milestone rests on measurable:

                same engine + same input hashes -> must be byte-identical
                same engine + different hashes  -> INPUT drift, legitimate
                different engine + same hashes  -> ENGINE drift

            Without input hashes, a figure that moved because SEC restated
            a filing is indistinguishable from one that moved because the
            engine changed, and the second is a defect while the first is
            the world.

runtime     Python version and platform. Deliberately thin: the project has
            one optional dependency (certifi), so a lockfile or a container
            digest would be ceremony. It exists so that a future divergence
            on identical inputs and commit is attributable rather than
            mysterious.

parameters  Every threshold the engine decides with, IMPORTED from the
            module that owns it. See PARAMETERS below -- the import is the
            whole point.

schema      The shape version of each artifact. A consumer that meets a
            higher number must refuse to parse rather than guess, because a
            newer schema may have changed the meaning of a field that still
            looks familiar.

artifacts   sha256 and byte length of each published file, hashed as
            WRITTEN. Hashing a re-serialization would drift from what is
            actually served.

THIS MODULE NEVER DECIDES ANYTHING
----------------------------------
It observes and records. It does not refuse to generate, does not gate a
publication, and does not interpret what it finds. The build-time verifier
and the frontend do that, from this record.
"""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import basis, context, normalize, price_vintage, share_integrity, take, ttm, valuation

ROOT = Path(__file__).resolve().parent.parent

# The manifest's own shape. A consumer meeting a higher number refuses.
MANIFEST_SCHEMA = 1

# Per-artifact shape versions. Bump one when its JSON shape changes in a way
# a consumer must notice -- not when its VALUES change, which is what the
# engine commit and input hashes are for.
ARTIFACT_SCHEMA: dict[str, int] = {
    "company.json": 1,
    "take.json": 1,
    "insights.json": 1,
    "calculated.json": 1,
    "synthesis.json": 1,
    "read.json": 1,
    "cross_context.json": 1,
    "diff.json": 1,
    "derivations.json": 1,
    "valuation.json": 1,
    "valuation_insights.json": 1,
    "gaps.json": 1,
}


# --- the parameter registry ----------------------------------------------
#
# EVERY VALUE HERE IS IMPORTED, NEVER RETYPED.
#
# A registry that restated the numbers would be free to drift from the
# engine, and a provenance record that lies is worse than none: it would
# make a wrong figure look audited. `tests/test_provenance.py` additionally
# walks src/*.py for module-level numeric constants and fails when one is
# neither registered here nor in UNREGISTERED_PARAMETERS below, so a
# parameter added next year cannot go unstamped in silence.

PARAMETERS: dict[str, float | int] = {
    "price_vintage.PRICE_VINTAGE_MAX_DAYS": price_vintage.PRICE_VINTAGE_MAX_DAYS,
    "context.TRAILING_WINDOW": context.TRAILING_WINDOW,
    "context._VALUATION_DEVIATION_BAND": context._VALUATION_DEVIATION_BAND,
    "ttm.TTM_QUARTERS": ttm.TTM_QUARTERS,
    # Recorded separately from ttm.TTM_QUARTERS even though the two agree
    # today: they are two constants, and assuming they agree is how they
    # start disagreeing.
    "valuation._TTM_QUARTERS": valuation._TTM_QUARTERS,
    # Milestone 16.2. The ceiling on how many runs of consecutive periods
    # the engine will consider for one period end before calling the period
    # bounds too tangled to resolve. It decides abstentions, so it is
    # provenance: the same filings under a different ceiling could publish a
    # figure where this run published none.
    "ttm.MAX_CHAINS": ttm.MAX_CHAINS,
    "basis._PRICE_JUMP": basis._PRICE_JUMP,
    "basis._RATIO_TOLERANCE": basis._RATIO_TOLERANCE,
    # Milestone 16.2. How closely a restatement must match a confirmed
    # corporate action for the action to explain it. It decides which
    # outputs carry a disclosure, so two runs that disagree on it disagree
    # about what the reader was told.
    "basis._RESTATEMENT_RATIO_TOLERANCE": basis._RESTATEMENT_RATIO_TOLERANCE,
    "basis._ASSERTION_WINDOW_DAYS": basis._ASSERTION_WINDOW_DAYS,
    "share_integrity._SCALE_TOLERANCE": share_integrity._SCALE_TOLERANCE,
    "share_integrity._INVERSE_TOLERANCE": share_integrity._INVERSE_TOLERANCE,
    "share_integrity._MATERIAL_RATIO": share_integrity._MATERIAL_RATIO,
    "share_integrity._BASIS_RATIO": share_integrity._BASIS_RATIO,
    "share_integrity._BASIS_NEIGHBOURS": share_integrity._BASIS_NEIGHBOURS,
    "share_integrity._BASIS_MIN_NEIGHBOURS": share_integrity._BASIS_MIN_NEIGHBOURS,
    "normalize._MAX_PROMPT_FILING_DAYS": normalize._MAX_PROMPT_FILING_DAYS,
    "normalize._MAX_PLAUSIBLE_FY_OFFSET": normalize._MAX_PLAUSIBLE_FY_OFFSET,
    "take._DEFAULT_TOPIC_WEIGHT": take._DEFAULT_TOPIC_WEIGHT,
    "take._STRONG_THRESHOLD": take._STRONG_THRESHOLD,
}

# Module-level numeric constants that are deliberately NOT provenance.
# Each entry needs a reason, because "it is not a parameter" is a judgement
# and the next reader deserves to see it rather than re-derive it.
UNREGISTERED_PARAMETERS: dict[str, str] = {
    "provenance.MANIFEST_SCHEMA": "the record's own version, carried in the record",
    "basis._SPLIT_SIZED_RATIO": "an alias of basis._PRICE_JUMP, which is registered",
}


def _git(*args: str) -> str | None:
    """Git output, or None when git cannot answer.

    None is a legitimate result: this must work in an exported tarball with
    no repository. A caller that cannot learn the commit records None, which
    the verifier and the frontend both read as "unknown" -- never as "fine".
    """
    try:
        done = subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return done.stdout.strip()


# The trees the pipeline writes. tools/restore_point.py copies exactly these.
GENERATED_TREES = ("data", "frontend/public/data")


def engine_commit() -> tuple[str | None, bool]:
    """(commit, dirty). `dirty` is True when the commit cannot be trusted to
    describe the code that ran -- including when there is no commit at all,
    because unknown provenance must never read as clean provenance."""
    commit = _git("rev-parse", "HEAD")
    if commit is None:
        return None, True
    # The pipeline's own output trees are excluded: every stage rewrites
    # them, so counting them made every stage after the first report a
    # dirty engine, and a clean stamp was unreachable by construction.
    # What the stamp vouches for is the CODE that ran, not its output.
    excludes = [f":(exclude){tree}" for tree in GENERATED_TREES]
    status = _git("status", "--porcelain", "--", ".", *excludes)
    if status is None:
        # git answered rev-parse but not status: unknown is never clean.
        return commit, True
    return commit, bool(status)


def runtime() -> dict:
    try:
        import certifi  # noqa: PLC0415

        certifi_version = getattr(certifi, "__version__", "present")
    except ImportError:
        # Absent is a normal state (requirements.txt calls it optional), so
        # it records as None rather than failing the stamp.
        certifi_version = None
    return {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "platform": platform.platform(terse=True),
        "certifi": certifi_version,
    }


def sha256_of(path: Path) -> str:
    """Of the bytes on disk, which is what gets served."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class InputSource:
    """One upstream file an artifact was computed from."""

    role: str  # "sec" | "market"
    path: Path
    provider: str

    def to_dict(self) -> dict:
        if not self.path.exists():
            # Recorded as absent rather than omitted: a missing input is
            # part of what produced the artifact.
            return {"role": self.role, "source_file": None, "sha256": None,
                    "provider": self.provider, "present": False}
        return {
            "role": self.role,
            "source_file": self.path.relative_to(ROOT).as_posix(),
            "sha256": sha256_of(self.path),
            "bytes": self.path.stat().st_size,
            "provider": self.provider,
            "present": True,
        }


def artifact_entries(ticker_dir: Path) -> list[dict]:
    """Every published file beside the manifest, hashed as written.

    The manifest cannot hash itself, so it is excluded; `publication.json`
    hashes each manifest in turn.
    """
    entries = []
    for path in sorted(ticker_dir.iterdir()):
        if not path.is_file() or path.name == MANIFEST_FILE:
            continue
        entries.append({
            "name": path.name,
            "sha256": sha256_of(path),
            "bytes": path.stat().st_size,
            "schema": ARTIFACT_SCHEMA.get(path.name),
        })
    return entries


MANIFEST_FILE = "manifest.json"
PUBLICATION_FILE = "publication.json"


def build_manifest(
    ticker: str,
    ticker_dir: Path,
    inputs: list[InputSource],
    validation: dict,
) -> dict:
    commit, dirty = engine_commit()
    return {
        "schema": MANIFEST_SCHEMA,
        "ticker": ticker,
        "generated_at": now(),
        "engine": {"commit": commit, "dirty": dirty},
        "runtime": runtime(),
        "parameters": dict(PARAMETERS),
        "artifact_schema": dict(ARTIFACT_SCHEMA),
        "inputs": [source.to_dict() for source in inputs],
        "artifacts": artifact_entries(ticker_dir),
        "validation": validation,
    }


def build_publication(dest_root: Path, tickers: list[str]) -> dict:
    """The root record: which tickers were published together, and the hash
    of each one's manifest.

    This is what makes PARTIAL publication detectable. Per-ticker manifests
    alone cannot: each one is internally consistent while the tree as a
    whole holds two vintages. `sync_data.write_manifest` reads companies.json
    back from whatever happens to be on disk, so a half-synced tree yields a
    company list that looks complete -- comparing it against this record is
    what exposes that.
    """
    commit, dirty = engine_commit()
    entries = []
    for ticker in tickers:
        manifest_path = dest_root / ticker / MANIFEST_FILE
        if not manifest_path.exists():
            entries.append({"ticker": ticker, "manifest_sha256": None, "present": False})
            continue
        manifest = json.loads(manifest_path.read_text())
        entries.append({
            "ticker": ticker,
            "manifest_sha256": sha256_of(manifest_path),
            "present": True,
            "generated_at": manifest.get("generated_at"),
            "engine_commit": (manifest.get("engine") or {}).get("commit"),
        })
    return {
        "schema": MANIFEST_SCHEMA,
        "published_at": now(),
        "engine": {"commit": commit, "dirty": dirty},
        "runtime": runtime(),
        "tool": "sync_data.py",
        "tickers": entries,
    }


# --- validation summaries -------------------------------------------------
#
# Counts, computed from the artifacts actually being published, so that the
# figures a reviewer checks come from the same bytes the frontend fetches --
# not from a pipeline log that may describe a different run.


def validation_summary(ticker_dir: Path) -> dict:
    """What a reviewer needs to see without opening the app.

    `stale_price_outputs` must be 0 by construction: src/valuation.py
    refuses a stale price before emitting. A non-zero count therefore means
    the guard did not run -- a bug, not data -- which is exactly why it is
    counted here from the output rather than trusted from the code.
    """
    summary: dict = {
        "price_vintage_max_days": price_vintage.PRICE_VINTAGE_MAX_DAYS,
        "valuation_outputs": 0,
        "stale_price_outputs": 0,
        "duplicate_period_keys": 0,
        "provenance_flagged_outputs": 0,
        "gap_counts_by_reason_code": {},
    }

    valuation_path = ticker_dir / "valuation.json"
    if valuation_path.exists():
        summary.update(_valuation_validation(valuation_path))

    gaps_path = ticker_dir / "gaps.json"
    if gaps_path.exists():
        summary["gap_counts_by_reason_code"] = _gap_counts(gaps_path)

    return summary


def _valuation_validation(path: Path) -> dict:
    from datetime import date

    by_metric = json.loads(path.read_text())
    total = stale = flagged = 0
    seen: set[tuple[str, str, str]] = set()
    duplicates = 0

    for metric, series in by_metric.items():
        for row in series:
            total += 1
            key = (metric, row["period_type"], row["end"])
            if key in seen:
                duplicates += 1
            seen.add(key)
            if row.get("provenance_flags"):
                flagged += 1
            price = next(
                (i for i in row.get("inputs", []) if i.get("metric") == "market_price"), None
            )
            if price is None:
                continue
            lag = (date.fromisoformat(price["end"]) - date.fromisoformat(row["end"])).days
            if lag > price_vintage.PRICE_VINTAGE_MAX_DAYS:
                stale += 1

    return {
        "valuation_outputs": total,
        "stale_price_outputs": stale,
        "duplicate_period_keys": duplicates,
        "provenance_flagged_outputs": flagged,
    }


def _gap_counts(path: Path) -> dict[str, int]:
    payload = json.loads(path.read_text())
    counts: dict[str, int] = {}
    for stage in (payload.get("stages") or {}).values():
        for level in ("period_level", "topic_level"):
            for gap in stage.get(level, []):
                code = gap.get("reason_code") or "unknown"
                counts[code] = counts.get(code, 0) + 1
    return dict(sorted(counts.items()))


def sec_input_for(ticker: str, cik: int) -> InputSource:
    return InputSource(
        role="sec",
        path=ROOT / "data" / "raw" / f"CIK{cik:010d}.json",
        provider="sec_edgar_companyfacts",
    )


def market_input_for(ticker: str) -> InputSource:
    return InputSource(
        role="market",
        path=ROOT / "data" / "market" / f"{ticker}_weekly.json",
        provider="alpha_vantage",
    )


def main(argv: list[str] | None = None) -> int:
    """Print this run's provenance, for inspection. Writes nothing."""
    commit, dirty = engine_commit()
    print(json.dumps({
        "engine": {"commit": commit, "dirty": dirty},
        "runtime": runtime(),
        "parameters": dict(PARAMETERS),
        "manifest_schema": MANIFEST_SCHEMA,
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
