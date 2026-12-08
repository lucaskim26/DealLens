"""Milestone 09A: Business Quality x Valuation synthesis.

Pure, read-only downstream layer: consumes an already-computed
DealLensTake (Fundamentals) and already-computed ValuationInsights
(Valuation), and describes the RELATIONSHIP between them. It never
recomputes, reweights, or feeds back into either axis -- calculations.py,
context.py, take.py's scoring formula, and valuation.py are all untouched
by this module and by Milestone 09A entirely.

No combined investment score exists anywhere here. The two axes stay
independently optional (`SynthesisResult.business_quality` /
`.valuation` can each be None on their own) and are only ever composed
into a plain-language `label`, never a number -- there is no field,
intermediate or otherwise, that blends a Fundamentals score with a
Valuation reading.

Business Quality is a straight re-classification of
`DealLensTake.verdict_score` using take.py's own `verdict_category()` --
same thresholds, same formula, nothing duplicated or overridden. None
(not a degenerate category) when no Take exists for a period, mirroring
`synthesize_take`'s own "never guess a verdict from nothing" rule one
layer up.

Valuation direction is the one genuinely new piece of logic this module
adds: translating each ValuationInsight's metric-relative "high"/"fair"/
"low" `level` into a cheap/rich/fair reading, correcting for FCF Yield's
inversion (it's fundamental/price, so a HIGH yield is CHEAP -- opposite of
P/E and Price-to-Book, which are price/fundamental and read HIGH as rich).
This exact rule already existed in the frontend
(ValuationSection.tsx's CHEAP_RICH_DIRECTION / summarizeDirection) --
ported here as the backend's authoritative version, not reinvented.
Classification is unanimous-or-mixed: every AVAILABLE metric must agree
to call it cheap or rich; any disagreement is "mixed" -- real, conflicting
evidence, kept distinct from "fair" (every available metric individually
reads close to its own median -- a different claim). None (not "fair")
when zero valuation metrics are available for a period: "fair" would
falsely claim a data-backed neutral read where there is actually no
evidence at all.

No arbitrary minimums: a direction can be asserted from as little as 1 of
3 available metrics -- the same posture Fundamentals already takes toward
low-coverage verdicts (Step 3's whole point was to make coverage VISIBLE,
not to suppress low-coverage reads). `metrics_available` is always carried
through, so a 1-of-3 read is never indistinguishable from a 3-of-3 one.
"""

from __future__ import annotations

from .models import (
    BusinessQualityRead,
    CalculatedMetric,
    DealLensTake,
    OutOfPeriodValuation,
    SynthesisResult,
    ValuationInsight,
    ValuationRead,
)
from .take import verdict_category

# Whether "high"/"low" reads as expensive or cheap depends on the metric:
# P/E and Price-to-Book are price/fundamental (high = rich), but FCF Yield
# is fundamental/price (high = cheap, like a bond yield). Ported from
# frontend/src/components/ValuationSection.tsx's CHEAP_RICH_DIRECTION --
# same table; this is now the backend's authoritative copy.
_CHEAP_RICH_DIRECTION: dict[str, dict[str, str]] = {
    "pe_ratio": {"high": "rich", "low": "cheap"},
    "price_to_book": {"high": "rich", "low": "cheap"},
    "fcf_yield": {"high": "cheap", "low": "rich"},
}

# Fixed order so `missing_metrics` is deterministic regardless of the
# order ValuationInsights happen to arrive in.
_ALL_VALUATION_METRICS = ("pe_ratio", "price_to_book", "fcf_yield")

# Small, independent category-to-phrase tables -- `_compose_label` joins
# them mechanically. Adding a category to either axis never requires
# touching a hand-written combination table, because there isn't one.
_BUSINESS_QUALITY_LABEL = {
    "strong": "Calidad del negocio sólida",
    "mixed": "Calidad del negocio mixta",
    "weak": "Calidad del negocio débil",
}
_BUSINESS_QUALITY_UNAVAILABLE_LABEL = "Evidencia insuficiente sobre el negocio"

_VALUATION_DIRECTION_LABEL = {
    "cheap": "Cotiza barata respecto de su propia historia",
    "rich": "Cotiza cara respecto de su propia historia",
    "fair": "Valuación en línea con su propia historia",
    "mixed": "Evidencia de valuación mixta",
}
_VALUATION_UNAVAILABLE_LABEL = "Evidencia de valuación insuficiente"


def classify_business_quality(take: DealLensTake | None) -> BusinessQualityRead | None:
    """None when no Take exists for this period -- "unavailable" is the
    ABSENCE of a BusinessQualityRead, not a value inside one."""
    if take is None:
        return None
    return BusinessQualityRead(
        period_type=take.period_type,
        fiscal_year=take.fiscal_year,
        end=take.end,
        quality=verdict_category(take.verdict_score),
        dimensions_available=take.dimensions_available,
        dimensions_expected=take.dimensions_expected,
    )


def flagged_valuation_metrics(
    valuation_results: list[CalculatedMetric], period_type: str,
) -> dict[str, tuple[str, ...]]:
    """metric -> the provenance flags its figures carry for this period.

    Milestone 16.2. Collected across the period's whole series rather than
    its latest figure: a reading built on a company's own trailing history
    rests on all of it, so a flag anywhere in the series it reads qualifies
    the reading. A metric with no flag is absent from the result.
    """
    collected: dict[str, set[str]] = {}
    for result in valuation_results:
        if result.period_type != period_type:
            continue
        if not result.provenance_flags:
            continue
        collected.setdefault(result.metric, set()).update(result.provenance_flags)
    return {metric: tuple(sorted(flags)) for metric, flags in collected.items()}


def classify_valuation(
    valuation_insights: list[ValuationInsight],
    period_type: str,
    flagged_metrics: dict[str, tuple[str, ...]] | None = None,
) -> ValuationRead | None:
    """None when zero valuation metrics are available for this period --
    "unavailable" is the ABSENCE of a ValuationRead, not a "fair" or
    "mixed" value inside one; both of those mean real evidence exists.

    `flagged_metrics` is optional, and its absence is recorded rather than
    assumed: a caller that does not supply it produces a reading whose
    `disclosed_metrics` is None, meaning "not assessed". Passing an empty
    mapping is the positive statement that nothing is flagged.
    """
    period_insights = [i for i in valuation_insights if i.period_type == period_type]
    if not period_insights:
        return None

    directions = [
        _CHEAP_RICH_DIRECTION.get(insight.metric, {}).get(insight.level, "fair")
        for insight in period_insights
    ]

    if all(d == "cheap" for d in directions):
        direction = "cheap"
    elif all(d == "rich" for d in directions):
        direction = "rich"
    elif all(d == "fair" for d in directions):
        direction = "fair"
    else:
        direction = "mixed"

    present_metrics = {i.metric for i in period_insights}
    missing_metrics = tuple(m for m in _ALL_VALUATION_METRICS if m not in present_metrics)
    anchor = max(period_insights, key=lambda i: i.end)

    return ValuationRead(
        period_type=period_type,
        fiscal_year=anchor.fiscal_year,
        end=anchor.end,
        direction=direction,
        metrics_available=len(period_insights),
        metrics_expected=len(_ALL_VALUATION_METRICS),
        missing_metrics=missing_metrics,
        # Only the metrics this reading actually rests on. A flag on a
        # metric that contributed nothing here would be a disclosure about
        # something else.
        disclosed_metrics=None if flagged_metrics is None else tuple(
            sorted(m for m in present_metrics if flagged_metrics.get(m))
        ),
    )


def _compose_label(business_quality: BusinessQualityRead | None, valuation: ValuationRead | None) -> str:
    """Mechanically joins two independently-resolved label fragments --
    never a hand-authored table of business-quality x valuation
    combinations. No buy/sell/hold language, no "value trap"/"quality
    compounder" style shorthand: every phrase describes a fact pattern."""
    quality_label = (
        _BUSINESS_QUALITY_LABEL[business_quality.quality] if business_quality else _BUSINESS_QUALITY_UNAVAILABLE_LABEL
    )
    valuation_label = (
        _VALUATION_DIRECTION_LABEL[valuation.direction] if valuation else _VALUATION_UNAVAILABLE_LABEL
    )
    return f"{quality_label} · {valuation_label}"


def split_by_period(
    valuation_insights: list[ValuationInsight],
    period_type: str,
    period_end: str | None,
) -> tuple[list[ValuationInsight], tuple[OutOfPeriodValuation, ...]]:
    """(readings for this period, readings that describe another period).

    v0.1 integrity rule: a valuation reading may describe a period only if
    its own `end` IS that period's end. Each valuation rule anchors on the
    latest period its metric happens to have, and for quarterly P/E that
    can be years old (a TTM window needs four discrete quarters of EPS, and
    fiscal Q4 EPS is rarely filed discretely). Letting that reading feed
    the current period's verdict claimed more than the evidence shows.

    `period_end` None means the caller has no period identity to anchor on
    (no Take); the latest end among the readings then defines the period,
    and the rule still applies, so readings of different periods are never
    combined into one verdict.
    """
    period_insights = [i for i in valuation_insights if i.period_type == period_type]
    if not period_insights:
        return [], ()
    anchor = period_end if period_end is not None else max(i.end for i in period_insights)
    current = [i for i in period_insights if i.end == anchor]
    elsewhere = tuple(
        OutOfPeriodValuation(metric=i.metric, end=i.end)
        for i in sorted(period_insights, key=lambda i: i.metric)
        if i.end != anchor
    )
    return current, elsewhere


def synthesize(
    take: DealLensTake | None,
    valuation_insights: list[ValuationInsight],
    period_type: str,
    flagged_metrics: dict[str, tuple[str, ...]] | None = None,
) -> SynthesisResult | None:
    """Combine one period's already-computed Business Quality and
    Valuation reads. None when NEITHER axis has any evidence for this
    period -- mirrors synthesize_take's "never guess a verdict from
    nothing" rule; there is no period identity to anchor a result to when
    both axes are empty. Never a forced quadrant: either axis alone is
    enough to produce a SynthesisResult."""
    business_quality = classify_business_quality(take)
    current, out_of_period = split_by_period(
        valuation_insights, period_type, business_quality.end if business_quality else None,
    )
    valuation = classify_valuation(current, period_type, flagged_metrics)

    if business_quality is None and valuation is None:
        return None

    anchor_fiscal_year = business_quality.fiscal_year if business_quality else valuation.fiscal_year
    anchor_end = business_quality.end if business_quality else valuation.end

    return SynthesisResult(
        period_type=period_type,
        fiscal_year=anchor_fiscal_year,
        end=anchor_end,
        business_quality=business_quality,
        valuation=valuation,
        label=_compose_label(business_quality, valuation),
        out_of_period_valuation=out_of_period,
    )


def synthesize_all(
    takes: dict[str, DealLensTake],
    valuation_insights: list[ValuationInsight],
    valuation_results: list[CalculatedMetric] | None = None,
) -> dict[str, SynthesisResult]:
    """Synthesize both period types. Returns e.g. {"FY": SynthesisResult,
    "Q": SynthesisResult} -- a period_type with no evidence on either axis
    is simply absent from the result (mirrors synthesize_takes's shape)."""
    results: dict[str, SynthesisResult] = {}
    for period_type in ("FY", "Q"):
        # None propagates as None, so a caller with no valuation figures to
        # hand produces "not assessed" rather than "nothing flagged".
        flagged = (
            None if valuation_results is None
            else flagged_valuation_metrics(valuation_results, period_type)
        )
        result = synthesize(
            takes.get(period_type), valuation_insights, period_type, flagged,
        )
        if result is not None:
            results[period_type] = result
    return results
