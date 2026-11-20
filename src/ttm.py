"""Milestone 15.11A: does a run of periods form a real trailing-twelve-months
window?

This module answers exactly one question and deliberately knows nothing else:

    Do these four periods sit end-to-end, with no gap, no overlap and no
    repetition?

It does not know what a P/E is, or an FCF Yield, or what the periods measure.
Infrastructure validates the window; methodology decides what the window
means. Keeping that line sharp is the point -- the same validator has to
serve calculations whose economics have nothing in common.

WHY THIS EXISTS
---------------
valuation.py built TTM windows by POSITION -- `q_facts[i - 3 : i + 1]` -- with
no check that the four quarters were actually consecutive. Measured across
the 16 covered companies, **625 of 1,664 windows (37.6%) were not**: 54.5% of
P/E windows and 20.7% of FCF Yield's. The worst summed four quarters spanning
**2,557 days** and labelled the result "trailing twelve months":

    WBD, anchored 2021-09-30:
        2014-10-01 -> 2014-12-31
        2021-01-01 -> 2021-03-31
        2021-04-01 -> 2021-06-30
        2021-07-01 -> 2021-09-30

That is the same defect M15.7 fixed for cash-flow trends -- a window
presented as consecutive when it is not -- in a different module.

WHY EXACT ADJACENCY, AND WHY NO TOLERANCE
-----------------------------------------
The rule is `next.start == previous.end + 1 day`. It never assumes a period
LENGTH, so 52/53-week filers, non-calendar fiscal years and drifting
quarter-ends all pass unharmed -- which a "roughly 90 days" or "roughly 365
days total" test would not.

No tolerance is warranted, and that is measured rather than assumed: of 1,728
adjacent pairs in the real data, **1,460 (84.5%) chain at exactly one day**,
254 have a genuine gap, and 14 overlap. There is no cluster at two or three
days. Filers either abut exactly or something is missing.

A span-based alternative was tested and rejected: it accepts 27 windows that
DOUBLE-COUNT a repeated quarter (INTC tags 2009-03-28..2009-06-27 and
2009-03-29..2009-06-27, the same quarter twice), because a duplicate does not
lengthen the span. Exact adjacency rejects those for free.

TWO WAYS TO FORM A CANDIDATE, AND WHY BOTH EXIST (Milestone 16.2)
-----------------------------------------------------------------
`evaluate_windows` forms candidates POSITIONALLY -- each run of four
consecutive entries in end-date order -- deliberately mirroring the
construction valuation.py already used, so that adopting it changed which
windows were ACCEPTED and never which were CONSIDERED. For FCF Yield, whose
quarters are keyed one-per-period-end upstream, that is the whole job.

It is not enough for P/E, and Milestone 16.2 measured why. Filers re-tag the
same quarter in a later filing with a start date a few days different, so
`diluted_eps` holds two facts for one `end`:

    SBUX, quarter ending 2009-06-28:
        2009-03-28 -> 2009-06-28   EPS 0.20   filed 2010-08-02
        2009-03-30 -> 2009-06-28   EPS 0.20   filed 2009-08-05

The duplicate sits BETWEEN a quarter and its true successor in sort order, so
a positional run of four can no longer reach the chain that is actually
consecutive. MELI's quarter ending 2012-09-30 has a perfectly good
twelve-month window -- 2011-10-01 through 2012-09-30, four quarters abutting
exactly -- which positional formation never considers, while the two windows
it does consider are a 5-day overlap and a double-count. Validating
positional candidates alone would therefore delete 5 sound historical periods
across the universe along with the bad ones.

`contiguous_chains` forms candidates by FOLLOWING THE ADJACENCY CHAIN
backwards from an anchor instead: at each step, every period ending the day
before the current one begins. Every chain it returns is contiguous by
construction, duplicates included or not, so nothing needs validating
afterwards -- and a re-tagged quarter is simply one more branch to walk
rather than a wall.

WHEN SEVERAL CHAINS SURVIVE, THIS MODULE DOES NOT CHOOSE. It returns all of
them. Only the caller knows what a window MEANS, so only the caller can see
whether two chains lead to the same answer; `AMBIGUOUS_WINDOW` is here for it
to say so when they do not.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

TTM_QUARTERS = 4

# Rejection vocabulary. These are `condition` values for a SkipReason, so a
# caller can turn any of them into an EvidenceGap without inventing wording.
NOT_CONTIGUOUS = "ttm_window_not_contiguous"
DUPLICATE_PERIOD = "ttm_window_duplicate_period"
UNBOUNDED_PERIOD = "ttm_window_period_bounds_unknown"
NO_CONTIGUOUS_PREDECESSOR = "ttm_window_no_contiguous_predecessor"
AMBIGUOUS_WINDOW = "ttm_window_ambiguous"

# Chain search guard. Real filings produce at most a handful of candidate
# chains (the largest observed over the current universe is 2). A larger
# number means the period bounds are too tangled to reason about, which is
# reported rather than explored.
MAX_CHAINS = 32


@dataclass(frozen=True)
class Period:
    """A period, and whatever the caller needs to find its way back.

    `payload` is opaque here on purpose -- this module must not be able to
    tell a share count from a cash flow."""

    start: str | None
    end: str
    payload: object = None


@dataclass(frozen=True)
class WindowResult:
    """One candidate window and whether it is usable.

    Invalid results carry `condition` and `detail` so the caller can record
    exactly why a period produced no value, rather than the value simply
    being absent."""

    anchor_end: str
    periods: tuple[Period, ...]
    valid: bool
    condition: str | None = None
    detail: str | None = None

    @property
    def span_days(self) -> int | None:
        """Calendar days the window covers, or None if a bound is unknown."""
        if self.periods[0].start is None:
            return None
        return (
            date.fromisoformat(self.periods[-1].end)
            - date.fromisoformat(self.periods[0].start)
        ).days + 1


def _adjacent(earlier: Period, later: Period) -> bool:
    if earlier.end is None or later.start is None:
        return False
    return date.fromisoformat(later.start) == date.fromisoformat(earlier.end) + timedelta(days=1)


def check_window(periods: tuple[Period, ...]) -> WindowResult:
    """Validate one candidate window, already in chronological order."""
    anchor = periods[-1].end

    unbounded = [p for p in periods if p.start is None]
    if unbounded:
        return WindowResult(
            anchor, periods, False, UNBOUNDED_PERIOD,
            f"{len(unbounded)} of {len(periods)} periods have no start date, so "
            f"consecutiveness cannot be established",
        )

    seen = {(p.start, p.end) for p in periods}
    if len(seen) != len(periods):
        return WindowResult(
            anchor, periods, False, DUPLICATE_PERIOD,
            "the same period appears more than once in this window, so its total "
            "would count that period twice",
        )

    for earlier, later in zip(periods, periods[1:]):
        if _adjacent(earlier, later):
            continue
        gap = (
            date.fromisoformat(later.start) - date.fromisoformat(earlier.end)
        ).days - 1
        return WindowResult(
            anchor, periods, False, NOT_CONTIGUOUS,
            f"{earlier.end} is followed by a period starting {later.start}, "
            f"leaving {'a gap of ' + str(gap) + ' days' if gap > 0 else 'an overlap'}; "
            f"these four periods do not form twelve consecutive months",
        )
    return WindowResult(anchor, periods, True)


def evaluate_windows(periods: list[Period], size: int = TTM_QUARTERS) -> list[WindowResult]:
    """Every candidate window over `periods`, each marked valid or not.

    Candidates are formed exactly as valuation.py forms them today -- each
    run of `size` consecutive entries in end-date order -- so that adopting
    this module changes WHICH windows are accepted, never which are
    considered. Invalid ones are returned rather than dropped: the caller
    needs them to record why a period has no value.
    """
    ordered = sorted(periods, key=lambda p: (p.end, p.start or ""))
    return [
        check_window(tuple(ordered[i - size + 1: i + 1]))
        for i in range(size - 1, len(ordered))
    ]


def valid_windows(periods: list[Period], size: int = TTM_QUARTERS) -> list[WindowResult]:
    return [w for w in evaluate_windows(periods, size) if w.valid]


# --------------------------------------------------------------------------
# Milestone 16.2: candidates formed by following adjacency, not by position.
# See "TWO WAYS TO FORM A CANDIDATE" in the module docstring.
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class ChainSet:
    """Every contiguous chain of `size` periods ending at one anchor date.

    `chains` is empty exactly when no such chain exists, and `condition` /
    `detail` then say why, in the same vocabulary a SkipReason uses. More
    than one chain is NOT an error here: this module cannot tell whether two
    chains mean the same thing, so it hands all of them back."""

    anchor_end: str
    chains: tuple[tuple[Period, ...], ...] = ()
    condition: str | None = None
    detail: str | None = None

    @property
    def unique(self) -> bool:
        return len(self.chains) == 1


def chain_index(periods: list[Period]) -> dict[str, tuple[Period, ...]]:
    """end date -> every period that ends on it, in a stable order.

    Built once and reused across anchors; `contiguous_chains` does not
    rebuild it per call."""
    grouped: dict[str, list[Period]] = defaultdict(list)
    for period in periods:
        grouped[period.end].append(period)
    return {
        end: tuple(sorted(group, key=lambda p: p.start or ""))
        for end, group in grouped.items()
    }


def _distinct(chains: list[tuple[Period, ...]]) -> list[tuple[Period, ...]]:
    """Chains that differ only in which copy of a period they traverse are
    one chain. Distinctness is by BOUNDS: a payload the caller attached
    cannot make two runs of the same twelve months into two windows."""
    seen: set[tuple[tuple[str | None, str], ...]] = set()
    unique: list[tuple[Period, ...]] = []
    for chain in chains:
        shape = tuple((p.start, p.end) for p in chain)
        if shape in seen:
            continue
        seen.add(shape)
        unique.append(chain)
    return unique


def contiguous_chains(
    index: dict[str, tuple[Period, ...]],
    anchor_end: str,
    size: int = TTM_QUARTERS,
) -> ChainSet:
    """Every chain of `size` periods ending at `anchor_end`, each of whose
    members begins the day after its predecessor ends.

    Contiguity is a property of how the chain is BUILT here, so a returned
    chain never needs `check_window` run over it. A period with no start
    date cannot be chained to anything and is reported as unbounded rather
    than assumed adjacent -- the same refusal `check_window` makes.
    """
    anchors = index.get(anchor_end, ())
    if not anchors:
        return ChainSet(
            anchor_end, (), NO_CONTIGUOUS_PREDECESSOR,
            f"no period ends {anchor_end}",
        )

    # Chains are grown newest-first: each entry is already in chronological
    # order, so `chain[0]` is the oldest period found so far. Each level is
    # deduplicated BY BOUNDS as it is built, so the same quarter recorded
    # twice with identical bounds stays one chain -- otherwise mere
    # repetition would multiply toward MAX_CHAINS and be reported as
    # ambiguity, which it is not.
    frontier = _distinct([(a,) for a in anchors])
    for found_so_far in range(1, size):
        grown: list[tuple[Period, ...]] = []
        wanted: list[str] = []
        unbounded = 0
        for chain in frontier:
            oldest = chain[0]
            if oldest.start is None:
                unbounded += 1
                continue
            want = (date.fromisoformat(oldest.start) - timedelta(days=1)).isoformat()
            if want not in wanted:
                wanted.append(want)
            for candidate in index.get(want, ()):
                grown.append((candidate,) + chain)
        grown = _distinct(grown)

        if not grown:
            if unbounded == len(frontier):
                return ChainSet(
                    anchor_end, (), UNBOUNDED_PERIOD,
                    f"the period ending {anchor_end} has no start date, so the "
                    f"quarters before it cannot be shown to be consecutive",
                )
            return ChainSet(
                anchor_end, (), NO_CONTIGUOUS_PREDECESSOR,
                f"found {found_so_far} of {size} consecutive periods ending "
                f"{anchor_end}: nothing ends "
                f"{' or '.join(sorted(wanted))}, so the next period back is "
                f"either missing or does not abut this one",
            )
        if len(grown) > MAX_CHAINS:
            return ChainSet(
                anchor_end, (), AMBIGUOUS_WINDOW,
                f"more than {MAX_CHAINS} different runs of consecutive periods end "
                f"{anchor_end}; these period bounds overlap too heavily to identify "
                f"one twelve-month window",
            )
        frontier = grown

    return ChainSet(anchor_end, tuple(frontier))


def anchor_ends(periods: list[Period]) -> list[str]:
    """Every distinct end date, oldest first -- one candidate anchor each.

    Distinctness is the point: a period end that two facts both claim is one
    anchor, so a caller iterating these cannot emit two outputs for it."""
    return sorted({p.end for p in periods})
