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
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

TTM_QUARTERS = 4

# Rejection vocabulary. These are `condition` values for a SkipReason, so a
# caller can turn any of them into an EvidenceGap without inventing wording.
NOT_CONTIGUOUS = "ttm_window_not_contiguous"
DUPLICATE_PERIOD = "ttm_window_duplicate_period"
UNBOUNDED_PERIOD = "ttm_window_period_bounds_unknown"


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
