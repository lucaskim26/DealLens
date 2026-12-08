#!/usr/bin/env python3
"""Compare two trees of published valuation artifacts, and report what one
says that the other does not.

WHY THIS EXISTS
---------------
On 2026-10-15 an audit found that the valuation figures the frontend serves
were generated on 2 Sep, before the five integrity milestones M15.9-M15.12.1
landed. The question "how wrong is the published data?" had no answer that
could be reproduced, only a hand-written script. This is that script, made
reviewable.

It is READ-ONLY. It opens two directory trees, compares them, and writes a
report to a path the caller names. It never touches either tree, never runs
the pipeline, and never fetches anything.

WHAT IT MEASURES
----------------
Three independent predicates over the join key (ticker, metric, period_type,
end), then their union:

    withdrawn   the key exists on the left and not on the right. The left
                published a figure the right's engine no longer produces.

    revalued    the key exists on both and the values differ by more than
                --tolerance (relative to the RIGHT value, which is the
                newer/reference side).

    stale       the left's own market_price input is dated more than
                --vintage-max-days after the period end. This needs no
                right-hand side at all: it applies src/price_vintage.py's
                rule to the left tree directly, which is why it catches
                defects the right tree may still contain.

The union is the honest headline, because the three overlap: a withdrawn
output is often withdrawn BECAUSE it was stale.

WHAT IT DOES NOT KNOW
---------------------
Neither tree carries an engine stamp today -- that is what the manifest work
(S4a) adds. So this tool CANNOT detect which engine commit produced either
side, and it must not pretend to. `--left-engine` / `--right-engine` are
free-text labels the operator asserts, and the report prints them marked as
asserted, not detected. A comparison whose baseline vintage is unknown
yields a LOWER BOUND, and the report says so.

USAGE
-----
    python3 tools/compare_artifacts.py \
        --left  frontend/public/data \
        --right data/valuation \
        --left-engine  "published 2 Sep, commit unknown" \
        --right-engine "data/ 10 Sep, commit unknown" \
        --json /tmp/report.json

Exit codes: 0 no findings, 1 findings, 2 usage or IO error.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

# Imported, never restated: the staleness threshold is the engine's own.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.price_vintage import PRICE_VINTAGE_MAX_DAYS  # noqa: E402

DEFAULT_TOLERANCE = 0.005
MARKET_PRICE_METRIC = "market_price"

# How many worst-case rows to name in the report. Enough to see the pattern
# without turning the report into the dataset.
WORST_N = 10


# --- loading --------------------------------------------------------------
#
# Two layouts exist in this repository and both must be readable, because
# the whole point is to compare them:
#
#   published:  <root>/{TICKER}/valuation.json
#   backend:    <root>/{TICKER}_valuation.json
#
# The layout is detected from what is on disk rather than passed in, so a
# caller cannot mislabel a tree and get a silently wrong comparison.


def detect_layout(root: Path) -> str:
    if not root.is_dir():
        raise FileNotFoundError(f"{root} is not a directory")
    if any(root.glob("*_valuation.json")):
        return "backend"
    if any(p.is_dir() and (p / "valuation.json").exists() for p in root.iterdir()):
        return "published"
    raise FileNotFoundError(
        f"{root} holds neither <TICKER>/valuation.json (published layout) "
        f"nor <TICKER>_valuation.json (backend layout)"
    )


def valuation_paths(root: Path) -> dict[str, Path]:
    """ticker -> its valuation.json, for whichever layout `root` uses."""
    layout = detect_layout(root)
    if layout == "backend":
        return {p.name.split("_")[0]: p for p in sorted(root.glob("*_valuation.json"))}
    return {
        p.name: p / "valuation.json"
        for p in sorted(root.iterdir())
        if p.is_dir() and (p / "valuation.json").exists()
    }


@dataclass(frozen=True)
class Output:
    """One valuation figure, keyed the way both trees agree on."""

    ticker: str
    metric: str
    period_type: str
    end: str
    value: float
    price: float | None
    price_date: str | None

    @property
    def key(self) -> tuple[str, str, str, str]:
        return (self.ticker, self.metric, self.period_type, self.end)

    @property
    def lag_days(self) -> int | None:
        """Days between the period end and the price that was paired with it."""
        if self.price_date is None:
            return None
        return (date.fromisoformat(self.price_date) - date.fromisoformat(self.end)).days


@dataclass(frozen=True)
class Duplicate:
    """One period holding more than one value for the same metric.

    Discovered while building this tool: both trees contain 8 of these on
    pe_ratio. They are reported, never resolved here -- see `load_tree`.
    """

    ticker: str
    metric: str
    period_type: str
    end: str
    values: tuple[float, ...]
    price_dates: tuple[str | None, ...]


def load_tree(root: Path) -> tuple[dict[tuple[str, str, str, str], Output], list[Duplicate]]:
    """Every output in `root`, keyed, plus the keys that were claimed twice.

    DUPLICATE KEYS ARE A FINDING, NOT AN ERROR, and not something to
    resolve. A period holding two values for one metric means the engine
    emitted an ambiguous result; which of the two the frontend renders
    depends on array order. This tool cannot know which is correct, so it
    keeps the FIRST for comparison purposes -- an arbitrary choice, made
    deterministic on purpose -- and reports the duplication separately so
    that the ambiguity is visible rather than resolved by accident.

    Raising instead would be defensible, but it would make the tool unable
    to measure the very trees it exists to measure.
    """
    outputs: dict[tuple[str, str, str, str], Output] = {}
    seen: dict[tuple[str, str, str, str], list[tuple[float, str | None]]] = {}

    for ticker, path in valuation_paths(root).items():
        by_metric = json.loads(path.read_text())
        for metric, series in by_metric.items():
            for row in series:
                price = next(
                    (i for i in row.get("inputs", []) if i.get("metric") == MARKET_PRICE_METRIC),
                    None,
                )
                out = Output(
                    ticker=ticker,
                    metric=metric,
                    period_type=row["period_type"],
                    end=row["end"],
                    value=row["value"],
                    price=None if price is None else price["value"],
                    price_date=None if price is None else price["end"],
                )
                seen.setdefault(out.key, []).append((out.value, out.price_date))
                # First wins. Deliberate and documented: see the docstring.
                outputs.setdefault(out.key, out)

    duplicates = [
        Duplicate(
            ticker=key[0], metric=key[1], period_type=key[2], end=key[3],
            values=tuple(v for v, _ in rows),
            price_dates=tuple(d for _, d in rows),
        )
        for key, rows in sorted(seen.items())
        if len(rows) > 1
    ]
    return outputs, duplicates


# --- the three predicates -------------------------------------------------


def is_revalued(left: Output, right: Output, tolerance: float) -> bool:
    """Relative to the RIGHT value, which is the reference side.

    The absolute floor exists so that a right value of exactly 0 does not
    make every left value a finding, and so float noise in the last bits is
    not reported as a revaluation.
    """
    return abs(left.value - right.value) > max(1e-6, abs(right.value) * tolerance)


def is_stale(out: Output, vintage_max_days: int) -> bool:
    """Exactly src/price_vintage.py's rule: a price dated MORE than the
    threshold after the period end does not stand for the period. Exactly
    the threshold is accepted, matching PriceVintage.stale."""
    lag = out.lag_days
    return lag is not None and lag > vintage_max_days


@dataclass
class Findings:
    withdrawn: list[Output] = field(default_factory=list)
    revalued: list[tuple[Output, Output]] = field(default_factory=list)
    stale: list[Output] = field(default_factory=list)
    # Keys on the right that the left never published. Not a defect in the
    # left -- it is coverage the newer engine ADDS -- but it must be
    # reported, because a comparison that only walks the left's keys would
    # never see a metric the right introduced.
    added: list[Output] = field(default_factory=list)

    @property
    def union_keys(self) -> set[tuple[str, str, str, str]]:
        keys = {o.key for o in self.withdrawn}
        keys |= {l.key for l, _ in self.revalued}
        keys |= {o.key for o in self.stale}
        return keys


def compare(
    left: dict[tuple[str, str, str, str], Output],
    right: dict[tuple[str, str, str, str], Output],
    tolerance: float,
    vintage_max_days: int,
) -> Findings:
    findings = Findings()
    for key, out in left.items():
        counterpart = right.get(key)
        if counterpart is None:
            findings.withdrawn.append(out)
        elif is_revalued(out, counterpart, tolerance):
            findings.revalued.append((out, counterpart))
        if is_stale(out, vintage_max_days):
            findings.stale.append(out)
    for key, out in right.items():
        if key not in left:
            findings.added.append(out)
    return findings


# --- reporting ------------------------------------------------------------


def per_ticker(left: dict, findings: Findings) -> dict[str, dict]:
    tickers = sorted({k[0] for k in left})
    union = findings.union_keys
    rows = {}
    for t in tickers:
        total = sum(1 for k in left if k[0] == t)
        rows[t] = {
            "outputs": total,
            "withdrawn": sum(1 for o in findings.withdrawn if o.ticker == t),
            "revalued": sum(1 for l, _ in findings.revalued if l.ticker == t),
            "stale": sum(1 for o in findings.stale if o.ticker == t),
            "union": sum(1 for k in union if k[0] == t),
        }
    return rows


def build_report(
    args,
    left: dict,
    right: dict,
    findings: Findings,
    left_duplicates: list[Duplicate],
    right_duplicates: list[Duplicate],
) -> dict:
    union = findings.union_keys
    return {
        "duplicate_keys": {
            "left": [
                {"ticker": d.ticker, "metric": d.metric, "period_type": d.period_type,
                 "end": d.end, "values": list(d.values), "price_dates": list(d.price_dates)}
                for d in left_duplicates
            ],
            "right": [
                {"ticker": d.ticker, "metric": d.metric, "period_type": d.period_type,
                 "end": d.end, "values": list(d.values), "price_dates": list(d.price_dates)}
                for d in right_duplicates
            ],
        },
        "parameters": {
            "tolerance": args.tolerance,
            "vintage_max_days": args.vintage_max_days,
            # Marked asserted, never detected: nothing in either tree
            # carries an engine stamp until the manifest work lands.
            "left_engine_asserted_by_operator": args.left_engine,
            "right_engine_asserted_by_operator": args.right_engine,
        },
        "trees": {
            "left": {"root": str(args.left), "layout": detect_layout(args.left), "outputs": len(left)},
            "right": {"root": str(args.right), "layout": detect_layout(args.right), "outputs": len(right)},
        },
        "totals": {
            "left_outputs": len(left),
            "right_outputs": len(right),
            "withdrawn": len(findings.withdrawn),
            "revalued": len(findings.revalued),
            "stale": len(findings.stale),
            "added_on_right": len(findings.added),
            "duplicate_keys_left": len(left_duplicates),
            "duplicate_keys_right": len(right_duplicates),
            "union": len(union),
            "union_share": round(len(union) / len(left), 4) if left else 0.0,
        },
        "per_ticker": per_ticker(left, findings),
        "worst_by_lag": [
            {
                "ticker": o.ticker, "metric": o.metric, "period_type": o.period_type,
                "end": o.end, "value": o.value, "price": o.price,
                "price_date": o.price_date, "lag_days": o.lag_days,
            }
            for o in sorted(findings.stale, key=lambda o: o.lag_days or 0, reverse=True)[:WORST_N]
        ],
        "worst_by_delta": [
            {
                "ticker": l.ticker, "metric": l.metric, "period_type": l.period_type,
                "end": l.end, "left_value": l.value, "right_value": r.value,
                "relative_delta": round(abs(l.value - r.value) / abs(r.value), 4) if r.value else None,
            }
            for l, r in sorted(
                findings.revalued,
                key=lambda pair: abs(pair[0].value - pair[1].value) / abs(pair[1].value) if pair[1].value else 0,
                reverse=True,
            )[:WORST_N]
        ],
    }


def print_report(report: dict) -> None:
    p, t = report["parameters"], report["totals"]
    print("Valuation artifact comparison")
    print(f"  left  {report['trees']['left']['root']}  ({report['trees']['left']['layout']} layout)")
    print(f"        engine, as asserted by the operator: {p['left_engine_asserted_by_operator']}")
    print(f"  right {report['trees']['right']['root']}  ({report['trees']['right']['layout']} layout)")
    print(f"        engine, as asserted by the operator: {p['right_engine_asserted_by_operator']}")
    print(f"  tolerance {p['tolerance']}   vintage_max_days {p['vintage_max_days']}")
    print()
    print(f"{'ticker':8}{'outputs':>9}{'withdrawn':>11}{'revalued':>10}{'stale':>8}{'union':>8}")
    for ticker, row in report["per_ticker"].items():
        print(
            f"{ticker:8}{row['outputs']:>9}{row['withdrawn']:>11}"
            f"{row['revalued']:>10}{row['stale']:>8}{row['union']:>8}"
        )
    print(
        f"{'TOTAL':8}{t['left_outputs']:>9}{t['withdrawn']:>11}"
        f"{t['revalued']:>10}{t['stale']:>8}{t['union']:>8}"
    )
    print()
    print(f"union: {t['union']} of {t['left_outputs']} left-hand outputs "
          f"({t['union_share'] * 100:.1f}%) are withdrawn, revalued or stale-priced")
    if t["added_on_right"]:
        print(f"the right tree also adds {t['added_on_right']} outputs the left never published")
    print()
    print("This is a LOWER BOUND whenever the right-hand engine is itself older than")
    print("HEAD: outputs a newer engine would refuse cannot appear as withdrawn here.")

    for side in ("left", "right"):
        dups = report["duplicate_keys"][side]
        if not dups:
            continue
        print(f"\n{len(dups)} period(s) on the {side} hold MORE THAN ONE value for one metric.")
        print("Which one the frontend renders depends on array order. Not resolved here:")
        for d in dups:
            print(f"  {d['ticker']:<6} {d['metric']:<14} {d['period_type']} {d['end']}  "
                  f"values={[round(v, 2) for v in d['values']]}  priced={d['price_dates']}")

    if report["worst_by_lag"]:
        print(f"\nworst {len(report['worst_by_lag'])} by price lag:")
        for r in report["worst_by_lag"]:
            print(f"  lag {r['lag_days']:>5}d  {r['ticker']:<6} {r['metric']:<14} "
                  f"period {r['end']}  priced {r['price_date']}  value={r['value']:.2f}")
    if report["worst_by_delta"]:
        print(f"\nworst {len(report['worst_by_delta'])} by value change:")
        for r in report["worst_by_delta"]:
            print(f"  {r['ticker']:<6} {r['metric']:<14} {r['end']}  "
                  f"{r['left_value']:.2f} -> {r['right_value']:.2f}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compare two trees of valuation artifacts (read-only).",
    )
    parser.add_argument("--left", type=Path, required=True,
                        help="the tree under scrutiny, e.g. frontend/public/data")
    parser.add_argument("--right", type=Path, required=True,
                        help="the reference tree, e.g. data/valuation")
    parser.add_argument("--tolerance", type=float, default=DEFAULT_TOLERANCE,
                        help=f"relative value-change threshold (default {DEFAULT_TOLERANCE})")
    parser.add_argument("--vintage-max-days", type=int, default=PRICE_VINTAGE_MAX_DAYS,
                        help=f"price staleness threshold (default {PRICE_VINTAGE_MAX_DAYS}, "
                             f"from src/price_vintage.py)")
    parser.add_argument("--left-engine", default="unknown",
                        help="operator's assertion about the left tree's engine; printed as asserted")
    parser.add_argument("--right-engine", default="unknown",
                        help="operator's assertion about the right tree's engine; printed as asserted")
    parser.add_argument("--json", type=Path, default=None,
                        help="also write the machine-readable report here")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        left, left_duplicates = load_tree(args.left)
        right, right_duplicates = load_tree(args.right)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    findings = compare(left, right, args.tolerance, args.vintage_max_days)
    report = build_report(args, left, right, findings, left_duplicates, right_duplicates)
    print_report(report)

    if args.json is not None:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2), newline="\n")
        print(f"\nwrote {args.json}")

    # A duplicated key is a finding in its own right, so it must affect the
    # exit code even when every value happens to agree.
    return 1 if (report["totals"]["union"] or left_duplicates or right_duplicates) else 0


if __name__ == "__main__":
    sys.exit(main())
