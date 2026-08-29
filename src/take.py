"""Deterministic synthesis: Insights -> a DealLensTake.

Consumes only `list[Insight]` (Milestone 03's output). No LLM, no
external API -- a documented, auditable weighted average, kept fully
transparent via `DealLensTake.basis`.

Takes are produced separately per period_type ("FY" and "Q"), never
pooled: a quarter's near-term momentum shouldn't dilute or be diluted by
the annual fundamentals story.

Scoring:

1. Each Insight's `topic` has a fixed weight (`_TOPIC_WEIGHTS`) -- FCF
   health and revenue growth carry more weight than margin trend, per
   product guidance. An unrecognized topic (e.g. a future rule added to
   context.py without updating this table) defaults to weight 1.0 rather
   than crashing; the weight actually used is always visible in `basis`.
2. Each Insight's `signal` maps to a fixed numeric score (`_SIGNAL_SCORE`).
   "warning" is a softer negative than "negative" -- shrinking-but-still-
   positive isn't as bad as negative-and-worsening.
3. `verdict_score` is a WEIGHTED AVERAGE, not a weighted sum:
   sum(weight * score) / sum(weight), over only the topics that actually
   produced an Insight for this period. Averaging (rather than summing)
   is what makes the score robust to missing insights -- e.g. if only
   cash_flow_health is available for a period, the score reflects that
   signal at full strength, rather than being dragged toward zero by
   two "missing" topics that a sum-based approach would implicitly treat
   as contributing 0.
4. `verdict_label` is read off two fixed thresholds (`_STRONG_THRESHOLD`,
   `_WEAK_THRESHOLD`): >= 0.4 is "Strong Fundamentals", <= -0.4 is "Weak
   Fundamentals", otherwise "Mixed Fundamentals". These require a fairly
   clean sweep of positive signals to earn "Strong" -- one strong positive
   alongside a real weakness elsewhere correctly lands as "Mixed", not
   "Strong" (verified against MELI's own FY data: strong FCF alone, offset
   by margin compression and inconclusive growth, scores 0.25 -> Mixed).

Conflicting signals (e.g. stellar growth, terrible margins) are not
specially resolved into a synthesized narrative -- that would drift back
toward the LLM-shaped territory this milestone is deliberately avoiding.
Instead both a populated bull_case and bear_case are surfaced side by
side, weighted proportionally in the score; showing both *is* the honest
handling of the conflict.

Robustness phase, Step 3: `synthesize_take` also takes the `skipped` list
(Step 2's `ContextSkipReason`s) alongside `insights`, purely to populate
`DealLensTake.dimensions_expected/dimensions_available/missing_dimensions`
-- observability, not a scoring change. The weighted-average formula above
is unchanged and still runs over only the topics with an actual Insight;
these fields exist so a verdict computed from 1 of 3 dimensions is
visibly different from one computed from 3 of 3, which was previously
indistinguishable from the Take alone (see VALIDATION_REPORT.md, Part 3
item 3 -- AAPL's FY +0.40 "Strong Fundamentals" from only 2 of 3
dimensions, silently).
"""

from __future__ import annotations

from .context import ContextSkipReason
from .models import DealLensTake, Insight, TakeSignal

_TOPIC_WEIGHTS = {
    "cash_flow_health": 1.5,
    "revenue_growth": 1.5,
    "margin_trend": 1.0,
    # Milestone 07 -- entered at the same conservative tier as margin_trend,
    # below growth/FCF's 1.5: new, unvalidated across companies yet (unlike
    # growth/margin/FCF, which the robustness phase just spent 5 steps
    # hardening). Explicit here rather than relying on the 1.0 default so
    # the decision is visible and doesn't silently drift if the default
    # ever changes.
    "current_ratio_health": 1.0,
    "leverage_trend": 1.0,
}
_DEFAULT_TOPIC_WEIGHT = 1.0

_SIGNAL_SCORE = {
    "positive": 1.0,
    "warning": -0.5,
    "negative": -1.0,
    "neutral": 0.0,
}

_STRONG_THRESHOLD = 0.4
_WEAK_THRESHOLD = -0.4


def verdict_category(score: float) -> str:
    """"strong" | "mixed" | "weak" -- the same thresholds and formula
    `_verdict_label` has always used, extracted so a downstream consumer
    (Milestone 09's synthesis layer) can classify a score without
    reverse-engineering it from the display string or duplicating the
    threshold constants. Purely a refactor: thresholds, scoring, and
    `_verdict_label`'s output are all unchanged."""
    if score >= _STRONG_THRESHOLD:
        return "strong"
    if score <= _WEAK_THRESHOLD:
        return "weak"
    return "mixed"


# Display labels for the three verdict categories. A lookup table rather
# than `f"{category.capitalize()} Fundamentals"` because Spanish adjectives
# agree with the noun's gender -- "Fundamentos sólidos", not a mechanical
# capitalize() of the category key.
_VERDICT_LABEL = {
    "strong": "Fundamentos sólidos",
    "mixed": "Fundamentos mixtos",
    "weak": "Fundamentos débiles",
}


def _verdict_label(score: float) -> str:
    return _VERDICT_LABEL[verdict_category(score)]


def synthesize_take(
    insights: list[Insight], skipped: list[ContextSkipReason], period_type: str
) -> DealLensTake | None:
    """Synthesize one period_type's Insights into a DealLensTake. None if
    no Insights exist for that period_type -- never guess a verdict from
    nothing."""
    period_insights = [i for i in insights if i.period_type == period_type]
    if not period_insights:
        return None

    missing_dimensions = tuple(s.topic for s in skipped if s.period_type == period_type)
    dimensions_available = len(period_insights)
    dimensions_expected = dimensions_available + len(missing_dimensions)

    anchor = max(period_insights, key=lambda i: i.end)

    bull: list[TakeSignal] = []
    bear: list[TakeSignal] = []
    neutral: list[TakeSignal] = []
    basis_parts: list[str] = []
    weighted_sum = 0.0
    total_weight = 0.0

    for insight in period_insights:
        weight = _TOPIC_WEIGHTS.get(insight.topic, _DEFAULT_TOPIC_WEIGHT)
        score = _SIGNAL_SCORE[insight.signal]
        weighted_sum += weight * score
        total_weight += weight
        basis_parts.append(f"{insight.topic}: {insight.signal} x{weight:g}")

        take_signal = TakeSignal(
            topic=insight.topic,
            headline=insight.headline,
            signal=insight.signal,
            weight=weight,
        )
        if insight.signal == "positive":
            bull.append(take_signal)
        elif insight.signal in ("negative", "warning"):
            bear.append(take_signal)
        else:
            neutral.append(take_signal)

    verdict_score = weighted_sum / total_weight if total_weight else 0.0
    verdict_label = _verdict_label(verdict_score)
    basis = ", ".join(basis_parts) + f" -> puntaje {verdict_score:+.2f} ({verdict_label})"

    return DealLensTake(
        period_type=period_type,
        fiscal_year=anchor.fiscal_year,
        end=anchor.end,
        bull_case=tuple(bull),
        bear_case=tuple(bear),
        neutral_notes=tuple(neutral),
        verdict_score=verdict_score,
        verdict_label=verdict_label,
        basis=basis,
        dimensions_expected=dimensions_expected,
        dimensions_available=dimensions_available,
        missing_dimensions=missing_dimensions,
    )


def synthesize_takes(insights: list[Insight], skipped: list[ContextSkipReason]) -> dict[str, DealLensTake]:
    """Synthesize takes for every period_type that has at least one
    Insight. Returns e.g. {"FY": DealLensTake, "Q": DealLensTake} -- a
    period_type with zero Insights is simply absent from the result."""
    takes: dict[str, DealLensTake] = {}
    for period_type in ("FY", "Q"):
        take = synthesize_take(insights, skipped, period_type)
        if take is not None:
            takes[period_type] = take
    return takes
