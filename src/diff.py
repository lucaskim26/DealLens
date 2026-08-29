"""Milestone 15: "What Changed?" -- period-over-period signal transitions.

The "time travel" mechanism: `context.generate_insights` only ever
classifies the MOST RECENT period for each (topic, period_type) --
`_trailing_metrics` takes the last `window` CalculatedMetrics and reads
`trailing[-1]` as "latest". Nothing persists what the classification was
for the period before that. But `calculated_by_metric` itself retains
FULL history (confirmed during design: 16+ years of FY, 49+ quarters of Q
for AAPL alone) -- the previous period's Insight isn't stored anywhere,
but it's fully reconstructible: drop the single most-recent
CalculatedMetric per (metric, period_type), then call the exact same,
UNMODIFIED `generate_insights`/`synthesize_take` against that shifted
dataset. This reruns identical rule logic -- same trailing window, same
thresholds, same ContextSkipReason coverage-gating -- against data shifted
back by one period, rather than a second, separately-maintained
classifier that could drift from the first.

This also means insufficient-history degradation one period back (a topic
that only recently accumulated enough trailing history to classify) is
handled entirely for free: the shifted generate_insights call naturally
produces a ContextSkipReason for that topic, exactly as it would for any
other case, and that topic is simply absent from PeriodDiff.transitions --
never guessed, never shown as "unchanged".

Rule: surface the transition, not explain its cause -- same discipline
Milestone 13 established for cross-metric relationships, applied to a
single metric across two periods instead of two metrics in one period.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from .context import generate_insights
from .models import CalculatedMetric, Insight, PeriodDiff, SignalTransition
from .take import synthesize_take

# Milestone 15.1: generous day-gap bands for "is this the immediately
# prior period" -- a disclosed, adjustable parameter, not a claim of exact
# calendar precision (same posture as _VALUATION_DEVIATION_BAND in
# context.py). Wide enough to tolerate normal fiscal-calendar variation
# (52/53-week fiscal years can shift a "FY" end by weeks; calendar
# quarters run 89-92 days) without misclassifying a genuinely-adjacent
# period as a gap, while still catching a real gap: KO's real Q comparison
# (189 days, ~2 quarters) falls well outside even this generous Q band.
_FY_ADJACENT_DAYS = (330, 400)
_Q_ADJACENT_DAYS = (75, 105)


def _is_adjacent(period_type: str, previous_end: str, current_end: str) -> bool:
    gap_days = (date.fromisoformat(current_end) - date.fromisoformat(previous_end)).days
    low, high = _FY_ADJACENT_DAYS if period_type == "FY" else _Q_ADJACENT_DAYS
    return low <= gap_days <= high


# Built from the same 4 values every Insight.signal already produces
# (src/context.py's copy tables) -- ranking is a formatting step over an
# already-classified value, not new classification.
_SIGNAL_RANK = {"negative": 0, "warning": 1, "neutral": 2, "positive": 3}

# Plain-English topic names for friendly_explanation -- deliberately a
# small, explicit lookup (same convention as every other category-to-
# phrase table in this project), not a generic title-casing of the topic
# key, so the wording stays genuinely beginner-friendly.
_TOPIC_LABEL = {
    "revenue_growth": "El crecimiento de ingresos",
    "margin_trend": "El margen bruto",
    "cash_flow_health": "El flujo de caja",
    "current_ratio_health": "La liquidez corriente",
    "leverage_trend": "El endeudamiento",
}

_CHANGE_VERB = {"upgrade": "mejoró", "downgrade": "se debilitó"}

# The four Insight.signal values as they read inside a Spanish sentence --
# these are display words, never the signal keys themselves.
_SIGNAL_WORD = {
    "positive": "positivo",
    "negative": "negativo",
    "warning": "alerta",
    "neutral": "neutral",
}


def _topic_label(topic: str) -> str:
    return _TOPIC_LABEL.get(topic, topic)


def _friendly_explanation(topic: str, signal_change: str, previous_signal: str, current_signal: str) -> str:
    label = _topic_label(topic)
    if signal_change == "unchanged":
        return f"{label} se mantuvo en {_SIGNAL_WORD[current_signal]}."
    return (f"{label} {_CHANGE_VERB[signal_change]} de {_SIGNAL_WORD[previous_signal]} "
            f"a {_SIGNAL_WORD[current_signal]}.")


def _shift_back_one_period(
    calculated_by_metric: dict[str, list[CalculatedMetric]],
) -> dict[str, list[CalculatedMetric]]:
    """Drops the single most-recent CalculatedMetric per (metric,
    period_type). If a metric has fewer periods than a rule's trailing
    window even before shifting, dropping one leaves even fewer -- the
    shifted generate_insights call will correctly produce a
    ContextSkipReason for it rather than this function needing to know
    anything about window sizes itself."""
    shifted: dict[str, list[CalculatedMetric]] = {}
    for metric_key, facts in calculated_by_metric.items():
        by_period_type: dict[str, list[CalculatedMetric]] = defaultdict(list)
        for f in facts:
            by_period_type[f.period_type].append(f)
        kept: list[CalculatedMetric] = []
        for group in by_period_type.values():
            ordered = sorted(group, key=lambda f: f.end)
            kept.extend(ordered[:-1])
        shifted[metric_key] = kept
    return shifted


def _index_by_topic(insights: list[Insight], period_type: str) -> dict[str, Insight]:
    return {i.topic: i for i in insights if i.period_type == period_type}


def _signal_change(previous_signal: str, current_signal: str) -> str:
    delta = _SIGNAL_RANK[current_signal] - _SIGNAL_RANK[previous_signal]
    if delta > 0:
        return "upgrade"
    if delta < 0:
        return "downgrade"
    return "unchanged"


def _build_transition(current: Insight, previous: Insight) -> SignalTransition:
    signal_change = _signal_change(previous.signal, current.signal)
    current_value = current.evidence[-1].value
    previous_value = previous.evidence[-1].value
    value_delta = current_value - previous_value
    value_pct_change = (current_value - previous_value) / previous_value if previous_value != 0 else None

    return SignalTransition(
        topic=current.topic,
        metric=current.metric,
        period_type=current.period_type,
        signal_change=signal_change,
        current=current,
        previous=previous,
        value_delta=value_delta,
        value_pct_change=value_pct_change,
        friendly_explanation=_friendly_explanation(current.topic, signal_change, previous.signal, current.signal),
    )


def generate_diff_all(calculated_by_metric: dict[str, list[CalculatedMetric]]) -> dict[str, PeriodDiff]:
    """{"FY": PeriodDiff, "Q": PeriodDiff} -- a period_type absent means
    there's no valid previous period to compare against at all (e.g. the
    company's very first tracked period)."""
    current_insights, current_skipped = generate_insights(calculated_by_metric)
    previous_insights, previous_skipped = generate_insights(_shift_back_one_period(calculated_by_metric))

    results: dict[str, PeriodDiff] = {}
    for period_type in ("FY", "Q"):
        current_take = synthesize_take(current_insights, current_skipped, period_type)
        previous_take = synthesize_take(previous_insights, previous_skipped, period_type)
        if current_take is None or previous_take is None:
            continue

        current_by_topic = _index_by_topic(current_insights, period_type)
        previous_by_topic = _index_by_topic(previous_insights, period_type)

        transitions = tuple(
            _build_transition(current_by_topic[topic], previous_by_topic[topic])
            for topic in sorted(set(current_by_topic) & set(previous_by_topic))
        )

        results[period_type] = PeriodDiff(
            period_type=period_type,
            current_end=current_take.end,
            previous_end=previous_take.end,
            previous_period_adjacent=_is_adjacent(period_type, previous_take.end, current_take.end),
            verdict_score_delta=current_take.verdict_score - previous_take.verdict_score,
            transitions=transitions,
        )

    return results
