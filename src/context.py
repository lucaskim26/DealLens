"""Rule-based, deterministic Context Engine.

Turns CalculatedMetric history (Milestone 02's output) into human-readable
Insights -- no LLM, no external API. Pure computation: this module only
consumes `dict[str, list[CalculatedMetric]]` and never touches raw or
normalized data directly.

Scope for this MVP: one Insight per rule per period_type ("FY" and "Q"),
describing the MOST RECENT period using a trailing window of history as
context -- this is a "where do things stand right now" engine, not a full
historical backtest. If fewer than the window size of comparable periods
exist (e.g. early in a company's history), the rule produces no Insight
for that period_type rather than guessing from partial data -- but that
absence is never silent: every rule returns a `ContextSkipReason`
alongside `None` explaining why, and `generate_insights` surfaces the
full list rather than swallowing it. A downstream reader (the Take
synthesis layer, or a person auditing the run) can then tell "this
dimension is genuinely neutral" apart from "this dimension is missing,"
which a bare `None` can't distinguish.

Three layers keep this from becoming a nested-if mess:

1. Pure math helpers (`_classify_direction`) -- take an ordered list of
   numbers, return a plain classification string. No knowledge of what
   the numbers mean.
2. Copy lookup tables (`_GROWTH_TREND_COPY` etc.) -- map a classification
   string (or a small tuple of them) to (signal, headline template). Adding
   or tweaking wording never touches the classification logic.
3. A rule registry (`RULES`) -- each rule is one function with a uniform
   signature that pulls its trailing window, classifies it, looks up copy,
   and builds an Insight. `generate_insights` just iterates the registry;
   adding a 4th rule means writing one function and appending it.

Note on "trailing window" here vs. Milestone 02's YoY matching: YoY growth
in calculations.py matches the SAME calendar period a year apart (Q2 2025
vs Q2 2024). The trend rules here instead take the last N SEQUENTIAL data
points of a given period_type (e.g. the last 3 quarters in a row, whatever
calendar quarters they are) to answer "is the recent trajectory improving
or worsening" -- a different, complementary question.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .models import CalculatedMetric, Insight, InsightEvidence

TRAILING_WINDOW = 3


@dataclass(frozen=True)
class ContextSkipReason:
    """Why a rule produced no Insight for one (topic, period_type) --
    mirrors calculations.py's SkipReason (same "never silently become
    neutral" principle, one layer up: missing evidence must be as visible
    as a missing calculation, not indistinguishable from a rule that ran
    and concluded nothing noteworthy)."""

    topic: str  # "revenue_growth" | "margin_trend" | "cash_flow_health"
    period_type: str  # "FY" | "Q"
    reason: str


# --- Layer 1: pure math helpers -----------------------------------------

def _classify_direction(values: list[float]) -> str:
    """Classify a sequence of values (oldest -> newest) as one of:
      "increasing"       -- every move is upward or flat, with at least one up
      "decreasing"       -- every move is downward or flat, with at least one down
      "flat"             -- every move is exactly zero
      "mixed"            -- the sequence reverses direction somewhere in the
                             window (at least one up move AND one down move) --
                             deliberately not collapsed into "flat", since a
                             genuine reversal is a different, less clean story
                             than stability
      "insufficient_data" -- fewer than 2 values; no direction can be read

    A plateau-then-move sequence like [40, 40, 42] is "increasing" (it
    never moves down), not "mixed" -- only an actual reversal is "mixed".
    """
    if len(values) < 2:
        return "insufficient_data"

    deltas = [values[i + 1] - values[i] for i in range(len(values) - 1)]
    has_up = any(d > 0 for d in deltas)
    has_down = any(d < 0 for d in deltas)

    if has_up and has_down:
        return "mixed"
    if has_up:
        return "increasing"
    if has_down:
        return "decreasing"
    return "flat"


# --- shared helpers for pulling a trailing window from calculated data ---

def _trailing_metrics(
    calculated_by_metric: dict[str, list[CalculatedMetric]],
    metric_key: str,
    period_type: str,
    window: int = TRAILING_WINDOW,
) -> list[CalculatedMetric] | None:
    """The most recent `window` CalculatedMetrics for one metric and period
    type, oldest -> newest. None if fewer than `window` are available --
    callers must skip (not guess) in that case."""
    facts = [f for f in calculated_by_metric.get(metric_key, []) if f.period_type == period_type]
    facts.sort(key=lambda f: f.end)
    if len(facts) < window:
        return None
    return facts[-window:]


def _make_evidence(facts: list[CalculatedMetric]) -> tuple[InsightEvidence, ...]:
    return tuple(
        InsightEvidence(
            metric=f.metric,
            period_type=f.period_type,
            fiscal_year=f.fiscal_year,
            end=f.end,
            value=f.value,
        )
        for f in facts
    )


def _format_ratio_sequence(facts: list[CalculatedMetric]) -> str:
    return " -> ".join(f"{f.value:.1%}" for f in facts)


def _format_usd_sequence(facts: list[CalculatedMetric]) -> str:
    return " -> ".join(f"${f.value:,.0f}" for f in facts)


def _insufficient_history_reason(
    calculated_by_metric: dict[str, list[CalculatedMetric]],
    metric_key: str,
    topic: str,
    period_type: str,
    window: int = TRAILING_WINDOW,
) -> ContextSkipReason:
    found = len([f for f in calculated_by_metric.get(metric_key, []) if f.period_type == period_type])
    return ContextSkipReason(
        topic=topic,
        period_type=period_type,
        reason=f"insufficient trailing history for {metric_key}: found {found} of {window} required {period_type} periods",
    )


# --- Layer 2: copy lookup tables ----------------------------------------

_GROWTH_TREND_COPY = {
    "increasing": ("positive", "Revenue growth is accelerating"),
    "decreasing": ("warning", "Revenue growth is decelerating"),
    "flat": ("neutral", "Revenue growth is steady"),
    "mixed": ("neutral", "Revenue growth trend is mixed"),
}

_MARGIN_TREND_COPY = {
    "increasing": ("positive", "Gross margin is expanding"),
    "decreasing": ("warning", "Gross margin is compressing"),
    "flat": ("neutral", "Gross margin is stable"),
    "mixed": ("neutral", "Gross margin trend is mixed"),
}

# Keyed by (is_healthy: current FCF >= 0, direction: _classify_direction result)
_FCF_HEALTH_COPY = {
    (True, "increasing"): ("positive", "Free cash flow is positive and growing"),
    (True, "decreasing"): ("warning", "Free cash flow is positive but shrinking"),
    (True, "flat"): ("positive", "Free cash flow is positive and stable"),
    (True, "mixed"): ("neutral", "Free cash flow is positive but inconsistent"),
    (False, "increasing"): ("warning", "Free cash flow is negative but improving"),
    (False, "decreasing"): ("negative", "Free cash flow is negative and worsening"),
    (False, "flat"): ("negative", "Free cash flow is negative and stable"),
    (False, "mixed"): ("negative", "Free cash flow is negative and inconsistent"),
}


# --- Layer 3: rules -------------------------------------------------------

def rule_revenue_growth_trend(
    calculated_by_metric: dict[str, list[CalculatedMetric]], period_type: str
) -> tuple[Insight | None, ContextSkipReason | None]:
    trailing = _trailing_metrics(calculated_by_metric, "revenue_yoy_growth", period_type)
    if trailing is None:
        return None, _insufficient_history_reason(
            calculated_by_metric, "revenue_yoy_growth", "revenue_growth", period_type
        )

    direction = _classify_direction([f.value for f in trailing])
    signal, headline = _GROWTH_TREND_COPY[direction]
    latest = trailing[-1]

    return Insight(
        topic="revenue_growth",
        metric="revenue_yoy_growth",
        period_type=period_type,
        fiscal_year=latest.fiscal_year,
        end=latest.end,
        signal=signal,
        headline=headline,
        detail=f"YoY revenue growth over the trailing {TRAILING_WINDOW} {period_type} periods: "
                f"{_format_ratio_sequence(trailing)}",
        evidence=_make_evidence(trailing),
    ), None


def rule_gross_margin_trend(
    calculated_by_metric: dict[str, list[CalculatedMetric]], period_type: str
) -> tuple[Insight | None, ContextSkipReason | None]:
    trailing = _trailing_metrics(calculated_by_metric, "gross_margin", period_type)
    if trailing is None:
        return None, _insufficient_history_reason(
            calculated_by_metric, "gross_margin", "margin_trend", period_type
        )

    direction = _classify_direction([f.value for f in trailing])
    signal, headline = _MARGIN_TREND_COPY[direction]
    latest = trailing[-1]

    return Insight(
        topic="margin_trend",
        metric="gross_margin",
        period_type=period_type,
        fiscal_year=latest.fiscal_year,
        end=latest.end,
        signal=signal,
        headline=headline,
        detail=f"Gross margin over the trailing {TRAILING_WINDOW} {period_type} periods: "
                f"{_format_ratio_sequence(trailing)}",
        evidence=_make_evidence(trailing),
    ), None


def rule_fcf_health(
    calculated_by_metric: dict[str, list[CalculatedMetric]], period_type: str
) -> tuple[Insight | None, ContextSkipReason | None]:
    trailing = _trailing_metrics(calculated_by_metric, "free_cash_flow", period_type)
    if trailing is None:
        return None, _insufficient_history_reason(
            calculated_by_metric, "free_cash_flow", "cash_flow_health", period_type
        )

    direction = _classify_direction([f.value for f in trailing])
    latest = trailing[-1]
    is_healthy = latest.value >= 0
    signal, headline = _FCF_HEALTH_COPY[(is_healthy, direction)]

    return Insight(
        topic="cash_flow_health",
        metric="free_cash_flow",
        period_type=period_type,
        fiscal_year=latest.fiscal_year,
        end=latest.end,
        signal=signal,
        headline=headline,
        detail=f"Free cash flow over the trailing {TRAILING_WINDOW} {period_type} periods: "
                f"{_format_usd_sequence(trailing)}",
        evidence=_make_evidence(trailing),
    ), None


RuleFn = Callable[[dict[str, list[CalculatedMetric]], str], "tuple[Insight | None, ContextSkipReason | None]"]

RULES: tuple[RuleFn, ...] = (
    rule_revenue_growth_trend,
    rule_gross_margin_trend,
    rule_fcf_health,
)

# Insights are generated for the most recent period of each of these types.
_INSIGHT_PERIOD_TYPES = ("FY", "Q")


def generate_insights(
    calculated_by_metric: dict[str, list[CalculatedMetric]],
) -> tuple[list[Insight], list[ContextSkipReason]]:
    """Run every rule for every period type in scope. Returns (insights,
    skipped) -- every rule that couldn't produce an Insight contributes an
    explicit ContextSkipReason instead of vanishing silently."""
    insights: list[Insight] = []
    skipped: list[ContextSkipReason] = []
    for period_type in _INSIGHT_PERIOD_TYPES:
        for rule in RULES:
            insight, skip = rule(calculated_by_metric, period_type)
            if insight is not None:
                insights.append(insight)
            if skip is not None:
                skipped.append(skip)
    return insights, skipped
