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
alongside the comparable one, and valuation.py chooses the comparable value
only for market capitalisation.
"""

from __future__ import annotations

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
    fact: NormalizedFact, events: list[BasisEvent]
) -> BasisAdjustment | None:
    """The transformation putting this share count on its period's as-traded
    basis, or None when none is needed or permitted.

    None means one of three things, and the caller must not conflate them
    with "no problem": no event lies between the period and its filing (the
    value is already as-traded), or the period spans an event (ineligible --
    check `spans_event` first and gap), or there are no events at all.
    """
    if not events:
        return None
    if spans_event(fact, events) is not None:
        return None  # caller must gap; never silently pass through
    applicable = [e for e in events if fact.end < e.date <= fact.filed]
    if not applicable:
        return None

    factor = 1.0
    for event in applicable:
        factor *= event.ratio
    if factor == 1.0:
        return None

    last = applicable[-1]
    return BasisAdjustment(
        action="stock_split",
        event_date=last.date,
        sec_ratio=last.ratio,
        price_ratio=last.price_ratio,
        sec_accession_numbers=tuple(a for e in applicable for a in e.accessions),
        reported_value=fact.value,
        adjustment_factor=factor,
        comparable_value=fact.value / factor,
        period_spans_event=False,
        eligibility=(
            f"the filer asserted a {last.ratio:g}:1 split and the price series shows an "
            f"independent {last.price_ratio:.2f}x discontinuity at {last.date}; this fact "
            f"was filed {fact.filed}, after the event, so it carries the restated basis, "
            f"and its own period ends {fact.end}, before the event, so it does not span it"
        ),
    )
