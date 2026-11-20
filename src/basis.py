"""Milestone 15.10: historical price / share-count basis comparability.

THE PROBLEM
-----------
Market Cap = price x diluted shares only means something when both sides are
quoted on the same share basis. They are not:

  * Alpha Vantage prices are AS-TRADED. AAPL closes at 645.57 on 2014-06-06
    and 91.28 the following week, across its 7:1 split. The series is
    discontinuous at the event, by design -- that is what the stock did.
  * SEC share counts are RESTATED. A 2013 quarter re-reported in a 2015
    filing carries the post-split basis, because that is what the filer
    published.

Multiplying a pre-split price by a post-split share count overstated AAPL's
market capitalisation sevenfold and published a Price-to-Book of 32.29 where
the quarters either side read about 4.7.

WHAT THIS MODULE DOES
---------------------
It transforms the share count back onto the as-traded basis of its own
period, and only when the evidence is strong enough to say what happened and
when. Splits are the first mechanism handled; mergers, spin-offs and stock
dividends are NOT, and are deliberately left as EvidenceGaps.

THE EVIDENCE TIERS, from the M15.10 Phase 2 validation
------------------------------------------------------
    SEC ratio + price confirmation, period does not span the event
        -> eligible for transformation
    SEC ratio without a trustworthy date
        -> NOT eligible. `StockholdersEquityNoteStockSplitConversionRatio1`
           is dated by the ASSERTING FILING's period end, not the event:
           TSLA asserts two splits across six filings with six dates. SEC
           says WHAT happened; only the price series says WHEN.
    price discontinuity without SEC corroboration
        -> NOT eligible. A detectable discontinuity is evidence of a
           discontinuity, not evidence of its cause -- a 2x move can be a
           split, a crash, or a large distribution. 13 such events exist in
           the current universe and none of them drive a transformation.
    period spans the event
        -> NOT eligible, and this is the subtle one. A weighted-average
           share count for a period CONTAINING a split already incorporates
           it, so dividing again yields a mathematically tidy number that is
           semantically wrong. TSLA's FY2020 is exactly this shape: it spans
           the 2020 5:1 while being restated by the 2022 3:1, and it was the
           one validated event that failed the market-cap continuity test.

Validated across all 16 companies: 8 events qualify, covering AAPL, NKE,
SBUX, NVDA and TSLA's 3:1. Reconstructed share counts land within ~3% of
their neighbours (SBUX within 0.3%), and market-cap discontinuity falls from
5.94x to 1.18x on AAPL's 7:1.

NOTHING HERE MUTATES A FACT. `BasisAdjustment` carries the reported value
alongside the comparable one, and valuation.py uses the comparable value only
where a per-share input meets a price.

MILESTONE 15.12.1: EVERY PER-SHARE INPUT, ON THE PRICE'S BASIS
-------------------------------------------------------------
M15.10 put share counts on the basis of their PERIOD END, which was right
only while the price happened to sit on that basis too. Diluted EPS was
never covered: P/E priced it at the same filing that supplied it, so a
split-restated EPS met a post-split price and the two agreed by accident.
M15.12 moved prices to the date figures were first public and exposed both:

    NVDA P/E Q 2024-04-28   537.4  (restated for the 10:1 split, pre-split price)
    NKE  P/B Q 2012-11-30     2.44 (split between period end and price; neighbours ~4.4)

The rule is now one rule:

    A per-share figure is on the share basis in force on the date of the
    filing that supplied it (`filed`), and is converted to the basis in
    force on the date of the price it is combined with.

`filed`, not `original_filed` and not the period end, because the value
being used IS the one that filing reported. Measured, not assumed: of 77
split-sized EPS restatements, 76 are exactly the confirmed splits dated
between the two filings (the 77th is cent rounding), and 63 of 63 share
restatements are. A quarter filed just after a split already carries the
post-split basis even though its period ended before it.

Direction. The same basis change moves the two inputs opposite ways:

    10:1 split between the filing and the price
        diluted shares  100M  -> 1B     (x 10)
        diluted EPS     1.70  -> 0.17   (/ 10)

Validated against an independent benchmark that involves no
transformation -- the EPS as originally filed, when that filing already sat
on the price's basis: 50 of 51 affected P/E outputs agree within 2%, the
51st within 2.3% (cent rounding multiplied by 10).

A PERIOD CONTAINING A SPLIT is still refused for SHARE COUNTS -- M15.10's
span guard is unchanged here and reopening it is its own milestone. For
EPS it is permitted, on filing evidence rather than inference: in every
verifiable case the filing covering such a quarter reports its diluted
shares on the fully post-split basis (AAPL 6.88x the prior quarter across
a 7:1, NVDA 9.98x across a 10:1), and its EPS equals net income over those
shares. Both affected outputs match the originally filed EPS within 2%.

A SPLIT-SIZED RESTATEMENT WITH NO CONFIRMED EVENT is not adjusted. KO
restated its EPS exactly 2:1 in 2012, but never tagged the SEC split
concept, so M15.10 cannot confirm the event. A 2x restatement alone does not
prove a split happened; it is refused, not repaired (see
`unconfirmed_split_sized_restatement`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .market_data import MarketPrice
from .models import BasisAdjustment, NormalizedFact

_SPLIT_RATIO_CONCEPT = "StockholdersEquityNoteStockSplitConversionRatio1"

# A price move this large between adjacent observations is a discontinuity
# worth explaining. Below it, ordinary volatility dominates.
_PRICE_JUMP = 1.8
# SEC's asserted ratio and the measured price move must agree this closely.
_RATIO_TOLERANCE = 0.25
# SEC's assertion is dated by the filing period, so it can trail the event by
# most of a year. Generous window, because the RATIO match carries the
# identification and the price jump carries the date.
_ASSERTION_WINDOW_DAYS = 400

# Milestone 15.12.1. Which per-share inputs a split rebases, and how. A share
# count scales WITH the split ratio; an amount per share scales against it.
_SHARE_COUNT = "share_count"
_PER_SHARE_AMOUNT = "per_share_amount"
_PER_SHARE_INPUTS = {
    "diluted_shares_outstanding": _SHARE_COUNT,
    "diluted_eps": _PER_SHARE_AMOUNT,
}
# A restatement at least this large between two filings of the same period
# is the size of a split. Same threshold as the price jump that dates one.
_SPLIT_SIZED_RATIO = _PRICE_JUMP

UNCONFIRMED_SPLIT_SIZED_EPS_RESTATEMENT = "unconfirmed_split_sized_eps_restatement"

# Milestone 16.2. How closely a restatement's own ratio must match a
# confirmed corporate action's for the action to EXPLAIN the restatement.
#
# Far tighter than _RATIO_TOLERANCE above, and for a reason: that one
# compares a filer's asserted ratio against a price move measured on WEEKLY
# closes, where ordinary trading noise rides along. This one compares two
# figures the filer reported for the same period, so the only contamination
# is the rounding of the reported number.
#
# Measured over the current universe. Of 160 restated inputs with a
# confirmed action between their two filings, every genuine
# re-denomination agrees to within 2.4% -- the worst, NVDA's diluted EPS
# for 2023-01-29, reads 10.235 against an asserted 10:1 because 0.174
# rounds to 0.17 in a figure reported to two decimals. The nearest
# NON-match is 49% out: NKE's cash flow from operations for 2012-05-31
# moved 1.7% while a 2:1 split sat in the window. Nothing at all falls
# between 2.4% and 49%, so this threshold sits in the middle of a 20-fold
# gap rather than on the edge of a judgement call.
_RESTATEMENT_RATIO_TOLERANCE = 0.10

# Classifications. Exactly one applies to any (fact, price) pair.
RESTATEMENT_NOT_APPLICABLE = "not_applicable"
RESTATEMENT_EXPLAINED_BY_SPLIT = "explained_by_confirmed_split"
RESTATEMENT_EXPLAINED_BY_SPLIT_SEQUENCE = "explained_by_confirmed_split_sequence"
RESTATEMENT_UNEXPLAINED = "unexplained"
RESTATEMENT_INDETERMINATE = "indeterminate"

RESTATEMENT_CLASSIFICATIONS: frozenset[str] = frozenset({
    RESTATEMENT_NOT_APPLICABLE,
    RESTATEMENT_EXPLAINED_BY_SPLIT,
    RESTATEMENT_EXPLAINED_BY_SPLIT_SEQUENCE,
    RESTATEMENT_UNEXPLAINED,
    RESTATEMENT_INDETERMINATE,
})


@dataclass(frozen=True)
class BasisEvent:
    """A corporate action with both a ratio and a trustworthy date."""

    date: str  # effective date, observed in the price series
    ratio: float  # asserted by the filer
    price_ratio: float  # measured, corroborating
    accessions: tuple[str, ...]


def _days(d: str) -> int:
    return int(d[:4]) * 372 + int(d[5:7]) * 31 + int(d[8:10])


def sec_split_assertions(company_facts: dict) -> list[tuple[str, float, str]]:
    """(asserted_date, forward ratio, accession) from the filer's own tag.

    A reverse split is asserted as a fraction (CVNA's 0.0556 = 1:18); it is
    normalised to a forward magnitude here and the direction is carried by
    the price series."""
    node = company_facts.get("facts", {}).get("us-gaap", {}).get(_SPLIT_RATIO_CONCEPT)
    if not node:
        return []
    out = []
    for values in node.get("units", {}).values():
        for fact in values:
            raw = fact.get("val")
            if not raw or abs(float(raw) - 1) < 0.01:
                continue
            ratio = float(raw)
            out.append((fact["end"], ratio if ratio > 1 else 1 / ratio, fact["accn"]))
    return out


def detect_basis_events(company_facts: dict, prices: list[MarketPrice]) -> list[BasisEvent]:
    """Price discontinuities that a SEC split assertion explains.

    The price series is the anchor because it is the only source that dates
    the event. An unexplained discontinuity produces no event at all.
    """
    assertions = sec_split_assertions(company_facts)
    if not assertions or len(prices) < 2:
        return []

    ordered = sorted(prices, key=lambda p: p.date)
    events: list[BasisEvent] = []
    for earlier, later in zip(ordered, ordered[1:]):
        if earlier.close <= 0 or later.close <= 0:
            continue
        measured = earlier.close / later.close
        if measured < _PRICE_JUMP:
            continue
        best = None
        for asserted_date, ratio, accn in assertions:
            if abs(ratio - measured) / measured > _RATIO_TOLERANCE:
                continue
            if abs(_days(asserted_date) - _days(later.date)) > _ASSERTION_WINDOW_DAYS:
                continue
            gap = abs(_days(asserted_date) - _days(later.date))
            if best is None or gap < best[0]:
                best = (gap, ratio, accn)
        if best is None:
            continue  # uncorroborated: a discontinuity of unknown cause
        events.append(
            BasisEvent(date=later.date, ratio=best[1], price_ratio=measured,
                       accessions=(best[2],))
        )
    return events


def spans_event(fact: NormalizedFact, events: list[BasisEvent]) -> BasisEvent | None:
    """The event a fact's own period contains, if any.

    Instant facts (`start is None`) are points in time and cannot span
    anything. A duration fact that contains an event carries a weighted
    average which already incorporates it."""
    if fact.start is None:
        return None
    for event in events:
        if fact.start < event.date <= fact.end:
            return event
    return None


def basis_adjustment(
    fact: NormalizedFact, events: list[BasisEvent], price_date: str
) -> BasisAdjustment | None:
    """The transformation putting a per-share input on the basis of the
    price dated `price_date`, or None when none is needed or permitted.

    Select the price FIRST: the target basis is the price's, and this module
    must not guess which price valuation will use.

    None means one of three things, and the caller must not conflate them
    with "no problem": no confirmed event lies between the fact's filing and
    the price (the value is already comparable), or the fact is a SHARE
    COUNT whose period spans an event (ineligible -- check `spans_event`
    first and gap), or there are no events at all.
    """
    kind = _PER_SHARE_INPUTS.get(fact.metric)
    if kind is None:
        raise ValueError(f"{fact.metric} is not a per-share input")
    if not events:
        return None
    spanned = spans_event(fact, events)
    if kind == _SHARE_COUNT and spanned is not None:
        return None  # caller must gap; never silently pass through

    # The two lists are mutually exclusive: one needs the price before the
    # filing, the other after it.
    price_behind = [e for e in events if price_date < e.date <= fact.filed]
    price_ahead = [e for e in events if fact.filed < e.date <= price_date]
    applicable = price_behind or price_ahead
    if not applicable:
        return None

    ratio = math.prod(e.ratio for e in applicable)
    # How many post-basis shares one filed-basis share has become, from the
    # fact's basis to the price's: > 1 when the price has seen splits the
    # fact has not.
    shares_per_share = ratio if price_ahead else 1 / ratio
    multiplier = shares_per_share if kind == _SHARE_COUNT else 1 / shares_per_share
    comparable = fact.value * multiplier

    last = applicable[-1]
    if price_ahead:
        timing = (f"the price ({price_date}) is after the split and the value was filed "
                  f"{fact.filed}, before it, so the value is still on the pre-split basis")
    else:
        timing = (f"the value was filed {fact.filed}, after the split, so it carries the "
                  f"restated basis, while the price ({price_date}) predates the split")
    span_note = ""
    if spanned is not None:
        span_note = ("; this period contains a split, which for a per-share amount is "
                     "permitted because its filing reports it on the fully post-split basis")
    return BasisAdjustment(
        action="stock_split",
        event_date=last.date,
        sec_ratio=last.ratio,
        price_ratio=last.price_ratio,
        sec_accession_numbers=tuple(a for e in applicable for a in e.accessions),
        reported_value=fact.value,
        adjustment_factor=1 / multiplier,
        comparable_value=comparable,
        period_spans_event=spanned is not None,
        eligibility=(
            f"the filer asserted a {last.ratio:g}:1 split and the price series shows an "
            f"independent {last.price_ratio:.2f}x discontinuity at {last.date}; {timing}"
            f"{span_note}"
        ),
        basis_from=fact.filed,
        basis_to=price_date,
    )


def unconfirmed_split_sized_restatement(
    fact: NormalizedFact, events: list[BasisEvent], price_date: str
) -> float | None:
    """The restatement ratio when a per-share figure was restated by a
    split-sized factor that no confirmed event explains, and the price
    predates the restating filing -- otherwise None.

    Such a value may be on a different basis from its price, but nothing
    confirms which, so the caller must gap rather than adjust. A price after
    the restating filing is not affected: it and the value share whatever
    basis that filing used.
    """
    if not fact.original_value or not fact.value or fact.original_filed is None:
        return None
    if price_date >= fact.filed:
        return None
    ratio = fact.original_value / fact.value
    if ratio <= 0:
        return None
    ratio = max(ratio, 1 / ratio)
    if ratio < _SPLIT_SIZED_RATIO:
        return None
    if any(fact.original_filed < e.date <= fact.filed for e in events):
        return None  # confirmed; `basis_adjustment` handles it
    return ratio


@dataclass(frozen=True)
class RestatementVerdict:
    """Whether a confirmed corporate action explains why this period's value
    changed between two filings -- and if not, what is left unexplained."""

    classification: str
    detail: str
    restated_ratio: float | None = None
    expected_value: float | None = None
    events: tuple[BasisEvent, ...] = ()

    @property
    def needs_disclosure(self) -> bool:
        """A reader must be told. True when the restatement is unexplained,
        and when there is not enough evidence to say either way -- "we
        cannot tell" is a disclosure, not a pass."""
        return self.classification in (
            RESTATEMENT_UNEXPLAINED, RESTATEMENT_INDETERMINATE,
        )


def classify_restatement(
    fact: NormalizedFact, events: list[BasisEvent], price_date: str
) -> RestatementVerdict:
    """Milestone 16.2. Does a confirmed corporate action explain this
    restatement?

    WHY THIS REPLACED WHAT CAME BEFORE. Milestone 16.1 asked
    `basis_adjustment(fact, events, price_date) is not None` and treated a
    non-None answer as proof that a split explained the restatement. It is
    not. That function answers a different question -- "does this value need
    converting to match this price?" -- and the two come apart in both
    directions:

      - it said EXPLAINED for 20 outputs where a confirmed split sits in the
        window but has nothing to do with the restatement, because the
        conversion it describes is between the value's basis and the price's,
        not between the two filings;
      - it said UNEXPLAINED-and-excluded for 104 outputs where a conversion
        was applied, which is no evidence at all about whether the
        restatement itself was a re-denomination.

    So the test here is the direct one. A corporate action explains a
    restatement only when all four hold:

      1. the action is CONFIRMED -- a filer-asserted ratio corroborated by an
         independent price discontinuity, which is what a BasisEvent is;
      2. it happened BETWEEN the two filings, so the later filing had reason
         to re-denominate and the earlier one did not;
      3. the figure is one a split re-denominates at all: a share count or a
         per-share amount, never a total;
      4. the restatement MATCHES the action -- right direction for that kind
         of figure, right magnitude within `_RESTATEMENT_RATIO_TOLERANCE`.

    Deliberately not inferred: that a split-sized ratio is a split (KO
    restated EPS exactly 2:1 in 2012 and never tagged a split), and that a
    confirmed action in the window re-denominated anything (NKE's cash flow
    from operations moved 1.7% across a 2:1 split, which the split does not
    touch).
    """
    if fact.revision_type != "material_restatement":
        return RestatementVerdict(
            RESTATEMENT_NOT_APPLICABLE,
            "this period's value was not materially restated",
        )
    if fact.original_filed is None:
        return RestatementVerdict(
            RESTATEMENT_NOT_APPLICABLE,
            "no earlier filing of this period is recorded, so there is no "
            "'before the restatement' for a price to fall inside",
        )
    if price_date >= fact.filed:
        return RestatementVerdict(
            RESTATEMENT_NOT_APPLICABLE,
            f"the price ({price_date}) is on or after the restating filing "
            f"({fact.filed}), so both sides carry the same basis",
        )

    window = tuple(
        e for e in events if fact.original_filed < e.date <= fact.filed
    )
    kind = _PER_SHARE_INPUTS.get(fact.metric)

    if not fact.original_value or not fact.value:
        return RestatementVerdict(
            RESTATEMENT_INDETERMINATE,
            f"this period was restated from {fact.original_value} to {fact.value}; "
            f"with a zero on one side the change cannot be compared against a "
            f"corporate action's ratio",
            events=window,
        )

    ratio = fact.original_value / fact.value

    if not window:
        return RestatementVerdict(
            RESTATEMENT_UNEXPLAINED,
            f"this period was restated from {fact.original_value:g} to "
            f"{fact.value:g} in a filing of {fact.filed}, and no confirmed "
            f"corporate action falls between {fact.original_filed} and "
            f"{fact.filed} to account for it",
            restated_ratio=ratio,
        )

    described = ", ".join(f"{e.ratio:g}:1 on {e.date}" for e in window)

    if kind is None:
        return RestatementVerdict(
            RESTATEMENT_UNEXPLAINED,
            f"a stock split re-denominates per-share figures; {fact.metric} is a "
            f"total, so the confirmed {described} cannot account for its "
            f"restatement from {fact.original_value:g} to {fact.value:g}",
            restated_ratio=ratio, events=window,
        )

    if ratio < 0:
        return RestatementVerdict(
            RESTATEMENT_UNEXPLAINED,
            f"this period was restated from {fact.original_value:g} to "
            f"{fact.value:g}, changing sign; no stock split does that, so the "
            f"confirmed {described} does not account for it",
            restated_ratio=ratio, events=window,
        )

    combined = math.prod(e.ratio for e in window)
    # Per-share semantics, the same ones basis_adjustment applies: a share
    # count scales WITH the split ratio, an amount per share against it.
    expected = (
        fact.original_value * combined if kind == _SHARE_COUNT
        else fact.original_value / combined
    )

    # Direction, checked on MAGNITUDE so a loss-making quarter restated from
    # -0.50 to -0.07 reads as the shrink it is rather than as growth.
    moved_up = abs(fact.value) > abs(fact.original_value)
    should_move_up = abs(expected) > abs(fact.original_value)
    if moved_up != should_move_up:
        return RestatementVerdict(
            RESTATEMENT_UNEXPLAINED,
            f"the confirmed {described} would have moved {fact.metric} for this "
            f"period to about {expected:g}, and it was restated to "
            f"{fact.value:g} instead -- the wrong way for a "
            f"{'share count' if kind == _SHARE_COUNT else 'per-share amount'}",
            restated_ratio=ratio, expected_value=expected, events=window,
        )

    if abs(fact.value - expected) > _RESTATEMENT_RATIO_TOLERANCE * abs(expected):
        return RestatementVerdict(
            RESTATEMENT_UNEXPLAINED,
            f"this period was restated from {fact.original_value:g} to "
            f"{fact.value:g}, a factor of {max(ratio, 1 / ratio):.3g}; the "
            f"confirmed {described} would have made it about {expected:g}, so "
            f"the corporate action does not account for the change",
            restated_ratio=ratio, expected_value=expected, events=window,
        )

    classification = (
        RESTATEMENT_EXPLAINED_BY_SPLIT if len(window) == 1
        else RESTATEMENT_EXPLAINED_BY_SPLIT_SEQUENCE
    )
    return RestatementVerdict(
        classification,
        f"the confirmed {described} re-denominated this period's {fact.metric} "
        f"from {fact.original_value:g} to {fact.value:g}, which is what a "
        f"{'share count' if kind == _SHARE_COUNT else 'per-share amount'} does "
        f"across that action; the figure's economic meaning is unchanged",
        restated_ratio=ratio, expected_value=expected, events=window,
    )
