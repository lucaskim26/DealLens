"""Milestone 13: Cross-Metric Context.

Detects observable relationships BETWEEN already-computed Fundamentals
Insights and Valuation ValuationInsights -- never a new computation, never
fed back into verdict_score, Business Quality, Valuation, or Synthesis.
Entirely parallel to src/synthesis.py and src/read.py: those describe the
relationship between the two AXES; this describes relationships between
individual METRICS, within or across those axes.

Rule: surface the relationship, not explain its cause. No rule here may
infer causality, attribute a decision to management, infer market
sentiment, or use language that implies investment advice. See each
rule's headline below for the exact, approved wording.

Exact-`end`-date matching is the one hard structural requirement every
rule shares. It is not a formality: cash_flow_health's `end` can legitimately
lag the other Fundamentals topics within the same period_type (traced to
cash_flow_from_operations often only being a genuine discrete quarter for
Q1 of each year -- see Milestone 12.1's intentional_not_derived work).
Comparing "the most recent revenue_growth" against "the most recent
cash_flow_health" without checking they're the SAME real-world period
could silently combine a Q2-2026 signal with a Q4-2025 one. Every rule
below anchors on one topic's own Insight, then looks up the companion
topic using that exact `end` as part of the lookup key -- a mismatched
period is a dictionary miss, not something a rule author has to
separately remember to check.
"""

from __future__ import annotations

from .models import CrossMetricInsight, Insight, ValuationInsight

# "unfavorable" spans warning and negative because not every topic can
# reach "negative" -- revenue_growth and margin_trend cap out at
# "warning" (see src/context.py's _GROWTH_TREND_COPY / _MARGIN_TREND_COPY).
# A rule checking membership in this set works correctly regardless of
# which subset of values a given topic can actually produce.
_UNFAVORABLE = frozenset({"warning", "negative"})

# fcf_yield's level is inverted relative to pe_ratio/price_to_book (high
# FCF yield reads CHEAP, the opposite of a high P/E or P/B). Reused
# directly from src/synthesis.py's _CHEAP_RICH_DIRECTION -- the backend's
# one authoritative copy of this table -- rather than redefined, so this
# module can never silently drift from Synthesis's own classification.
_CHEAP_RICH_DIRECTION: dict[str, dict[str, str]] = {
    "pe_ratio": {"high": "rich", "low": "cheap"},
    "price_to_book": {"high": "rich", "low": "cheap"},
    "fcf_yield": {"high": "cheap", "low": "rich"},
}


def _index_by_topic_period(items) -> dict[tuple[str, str], object]:
    """(topic, period_type) -> the item. generate_insights/
    generate_valuation_insights already guarantee at most one Insight/
    ValuationInsight per (topic, period_type), so this lookup is always
    unambiguous -- used only to discover a topic's OWN end date, never to
    find a companion signal (see _index_by_topic_period_end for that)."""
    return {(i.topic, i.period_type): i for i in items}


def _index_by_topic_period_end(items) -> dict[tuple[str, str, str], object]:
    """(topic, period_type, end) -> the item. Used to look up a companion
    signal by the EXACT end date the anchor signal already has -- a
    mismatched period is a missing key, not a value to compare against."""
    return {(i.topic, i.period_type, i.end): i for i in items}


def rule_profitability_vs_liquidity(
    fund_by_topic_period: dict, fund_by_topic_period_end: dict, val_by_topic_period_end: dict, period_type: str,
) -> CrossMetricInsight | None:
    """Divergence: margin_trend positive + current_ratio_health unfavorable.
    Two independently-sourced axes (income statement vs. balance sheet) --
    real live case: AAPL FY."""
    margin = fund_by_topic_period.get(("margin_trend", period_type))
    if margin is None or margin.signal != "positive":
        return None
    current_ratio = fund_by_topic_period_end.get(("current_ratio_health", period_type, margin.end))
    if current_ratio is None or current_ratio.signal not in _UNFAVORABLE:
        return None

    return CrossMetricInsight(
        relationship="profitability_vs_liquidity",
        kind="divergence",
        period_type=period_type,
        fiscal_year=margin.fiscal_year,
        end=margin.end,
        headline="La rentabilidad está mejorando mientras la liquidez de corto plazo se debilita.",
        primary=margin,
        secondary=current_ratio,
    )


def rule_leverage_vs_valuation(
    fund_by_topic_period: dict, fund_by_topic_period_end: dict, val_by_topic_period_end: dict, period_type: str,
) -> CrossMetricInsight | None:
    """Mechanical cross-check: leverage moving unfavorably while
    Price-to-Book reads cheap. P/B is priced off book equity, which
    leverage directly affects -- the point is not that leverage CAUSED the
    reading, only that the two should be read together. Real live case:
    MELI, both FY and Q."""
    leverage = fund_by_topic_period.get(("leverage_trend", period_type))
    if leverage is None or leverage.signal not in _UNFAVORABLE:
        return None
    pb = val_by_topic_period_end.get(("pb_valuation", period_type, leverage.end))
    if pb is None:
        return None
    direction = _CHEAP_RICH_DIRECTION.get(pb.metric, {}).get(pb.level, "fair")
    if direction != "cheap":
        return None

    return CrossMetricInsight(
        relationship="leverage_vs_valuation",
        kind="mechanical",
        period_type=period_type,
        fiscal_year=leverage.fiscal_year,
        end=leverage.end,
        headline=(
            "El precio/valor libro se ubica bajo respecto de su propia historia mientras el "
            "endeudamiento también se mueve de forma desfavorable; conviene leer la valuación "
            "junto con el cambio en la estructura del balance."
        ),
        primary=leverage,
        secondary=pb,
    )


def rule_growth_vs_profitability(
    fund_by_topic_period: dict, fund_by_topic_period_end: dict, val_by_topic_period_end: dict, period_type: str,
) -> CrossMetricInsight | None:
    """One relationship, two kinds: revenue_growth positive + margin_trend
    warning is a divergence; revenue_growth positive + margin_trend
    positive is a reinforcement. Real live cases: AAPL FY (reinforcement);
    no live case yet for the divergence branch."""
    growth = fund_by_topic_period.get(("revenue_growth", period_type))
    if growth is None or growth.signal != "positive":
        return None
    margin = fund_by_topic_period_end.get(("margin_trend", period_type, growth.end))
    if margin is None:
        return None

    if margin.signal == "warning":
        kind, headline = "divergence", "Los ingresos crecen mientras el margen bruto se comprime."
    elif margin.signal == "positive":
        kind, headline = "reinforcement", "El crecimiento viene acompañado de una rentabilidad en mejora."
    else:
        return None

    return CrossMetricInsight(
        relationship="growth_vs_profitability",
        kind=kind,
        period_type=period_type,
        fiscal_year=growth.fiscal_year,
        end=growth.end,
        headline=headline,
        primary=growth,
        secondary=margin,
    )


def rule_leverage_vs_cash_generation(
    fund_by_topic_period: dict, fund_by_topic_period_end: dict, val_by_topic_period_end: dict, period_type: str,
) -> CrossMetricInsight | None:
    """Divergence: leverage and cash generation both moving unfavorably in
    the same period -- co-occurrence only, never a distress prediction. No
    live case in the current 4-company dataset (MELI has unfavorable
    leverage but favorable/neutral cash flow in the same periods; KO has
    no leverage_trend at all)."""
    leverage = fund_by_topic_period.get(("leverage_trend", period_type))
    if leverage is None or leverage.signal not in _UNFAVORABLE:
        return None
    cash_flow = fund_by_topic_period_end.get(("cash_flow_health", period_type, leverage.end))
    if cash_flow is None or cash_flow.signal not in _UNFAVORABLE:
        return None

    return CrossMetricInsight(
        relationship="leverage_vs_cash_generation",
        kind="divergence",
        period_type=period_type,
        fiscal_year=leverage.fiscal_year,
        end=leverage.end,
        headline="El endeudamiento y la generación de caja se mueven ambos en dirección desfavorable en este período.",
        primary=leverage,
        secondary=cash_flow,
    )


CROSS_METRIC_RULES = (
    rule_profitability_vs_liquidity,
    rule_leverage_vs_valuation,
    rule_growth_vs_profitability,
    rule_leverage_vs_cash_generation,
)


def generate_cross_metric_insights(
    insights: list[Insight],
    valuation_insights: list[ValuationInsight],
) -> dict[str, list[CrossMetricInsight]]:
    """{"FY": [...], "Q": [...]} -- zero or more relationships per period.
    A period_type with no relationships detected is present with an empty
    list, not absent -- distinguishes "nothing to report" from "never
    evaluated" the same way an empty bull_case list does on DealLensTake."""
    fund_by_topic_period = _index_by_topic_period(insights)
    fund_by_topic_period_end = _index_by_topic_period_end(insights)
    val_by_topic_period_end = _index_by_topic_period_end(valuation_insights)

    results: dict[str, list[CrossMetricInsight]] = {"FY": [], "Q": []}
    for period_type in ("FY", "Q"):
        for rule in CROSS_METRIC_RULES:
            insight = rule(fund_by_topic_period, fund_by_topic_period_end, val_by_topic_period_end, period_type)
            if insight is not None:
                results[period_type].append(insight)
    return results
