"""Milestone 15.12: which market price belongs to a period's fundamentals?

THE RULE THAT WAS ALREADY RIGHT
-------------------------------
A period is priced at the first close ON OR AFTER its fundamentals became
public, never at the period end. The market did not know a quarter's EPS on
the day the quarter ended. Measured across all 2,407 valuation outputs, a
period-end anchor is look-ahead on every single one of them, so the period
end is never used as the anchor -- not even as a fallback.

THE DEFECT
----------
"Became public" was read from `fact.filed`, which is the filing that
supplied the SELECTED value. When a later filing restated the period, that is
the later filing, and the price moved with it:

    AAPL, Q ending 2012-12-29, P/E 3.35
        priced at 2014-10-31 ($108.00), nearly two years after the quarter

229 outputs were priced more than a year after their period ended.

THE ANCHOR
----------
The date a figure first became public is `original_filed` -- the first
filing that reported the period -- and `filed` only when no earlier filing
exists. A calculation consuming several facts is anchored on the LATEST of
their first-public dates: the price may not precede any input it is paired
with. This cuts the >1-year outputs from 229 to 72 and introduces no
look-ahead.

A derived quarter was never filed, so it has no `original_filed`; its `filed`
is the later of its two operands' selected filings (see derive.py). That is
the fallback, and the staleness guard below catches it if it drifts.

THE STALENESS GUARD
-------------------
Some periods have no contemporaneous price that is also after the data was
public. The residual 72 are overwhelmingly 2007-2009 periods whose first
structured appearance is a comparative in a filing two years later. For
those, the honest answer is not a later price but no price.

A price dated more than PRICE_VINTAGE_MAX_DAYS after the period end is
refused. 180 days is an EVIDENCE GUARD, not a claim about economics: SEC
deadlines put p95 of first-filing lag at 59 days, and the observed
distribution is empty between roughly 100 and 400 days, so any threshold in
that range separates the same cases. The rule is purely temporal; it names
no company, era or period.

The lag is measured from the period end to the PRICE date, not the anchor,
so a hole in the price series after a timely filing is caught the same way
as a late filing. Exactly 180 days is accepted.

KNOWN PROVENANCE DEBT (M15.12B, deliberately not solved here)
-------------------------------------------------------------
`original_filed` is "the first filing we recorded for this period", which
is not always the date the figure first became public:

  * CONCEPT MIGRATION. Provenance is tracked per concept, so a figure first
    tagged under an older concept looks newer than it is. AAPL's FY2015
    operating cash flow was public 2015-10-28 under
    `...ContinuingOperations` but is dated to a 2017 filing. 12 of the 155
    stale gaps are this.
  * DERIVED FACTS carry the later operand's SELECTED filing, which may be a
    restatement, and no `original_filed` of their own. In 12 of the 50
    stale gaps involving a derived input, the operands' original filings
    would have been timely.

Both fail safe: a false gap, never a false value.

The third one does not fail safe. A MATERIALLY RESTATED value is paired
with the price at its ORIGINAL filing, when the restated number did not
yet exist. This removes the look-ahead on price, but still lets
restated information be paired with an older price: a number that is
arithmetically valid but economically inconsistent. It is recorded here so
it is not mistaken for solved.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .market_data import MarketPrice, find_price_on_or_after
from .models import NormalizedFact

PRICE_VINTAGE_MAX_DAYS = 180

# A `condition` value for SkipReason / EvidenceGap.
STALE_PRICE_VINTAGE = "stale_price_vintage"


def first_public_date(fact: NormalizedFact) -> str:
    """When this period's figure first reached the market."""
    return fact.original_filed or fact.filed


@dataclass(frozen=True)
class PriceVintage:
    """The price selected for one period, or why none is usable.

    `price is None` means the cached series ends before the anchor -- the
    pre-existing "no cached market price" case. `stale` means a price exists
    but is too far from the period to stand for it."""

    anchor: str
    period_end: str
    price: MarketPrice | None
    lag_days: int | None = None

    @property
    def stale(self) -> bool:
        return self.lag_days is not None and self.lag_days > PRICE_VINTAGE_MAX_DAYS

    def stale_detail(self) -> str:
        return (
            f"the earliest price available after these figures were first public "
            f"({self.anchor}) is dated {self.price.date}, {self.lag_days} days after the "
            f"period ended {self.period_end}; beyond {PRICE_VINTAGE_MAX_DAYS} days a price no "
            f"longer stands for the period, so no contemporaneous price is available"
        )


def select_price(
    prices: list[MarketPrice], period_end: str, source_facts: tuple[NormalizedFact, ...],
) -> PriceVintage:
    """The price for a period whose value is computed from `source_facts`."""
    anchor = max(first_public_date(f) for f in source_facts)
    price = find_price_on_or_after(prices, anchor)
    if price is None:
        return PriceVintage(anchor=anchor, period_end=period_end, price=None)
    lag = (date.fromisoformat(price.date) - date.fromisoformat(period_end)).days
    return PriceVintage(anchor=anchor, period_end=period_end, price=price, lag_days=lag)
