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

Milestone 07 adds a Financial Health dimension (`rule_current_ratio_health`,
`rule_leverage_trend`) reading calculations.py's new balance-sheet ratios.
These are "instant" facts (CalculatedMetric.period_type is
"instant-FY"/"instant-Q", not "FY"/"Q" -- see `_INSTANT_PERIOD_TYPE`), so
the two rules translate internally; everything else downstream still only
ever sees plain "FY"/"Q". Leverage deliberately has no absolute "healthy"
threshold (acceptable leverage is industry-dependent) except one
industry-agnostic case handled as a distress override rather than folded
into the trend copy: liabilities exceeding assets outright.

Milestone 08 adds a Valuation dimension (`rule_pe_valuation`,
`rule_pb_valuation`, `rule_fcf_yield_valuation`, reading src/valuation.py's
multiples) that is architecturally separate from everything above it, not
just a 6th/7th/8th entry in `RULES`. Valuation has no universal "good"
level the way Current Ratio >= 1.0 does -- a P/E of 30 is cheap for one
company and expensive for another -- so the only evidence-grounded
comparison available is a company against its OWN trading history:
`generate_valuation_insights` and `VALUATION_RULES` are a fully separate
registry/entry-point pair, producing `ValuationInsight` objects (a `level`
of "high"/"fair"/"low" relative to the company's own trailing median, not
a `signal` of "positive"/"negative") that cannot be passed to
take.synthesize_take at all -- a type mismatch, not just an unweighted
topic. See `models.ValuationInsight`'s docstring for the full reasoning.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from typing import Callable

from .models import CalculatedMetric, EvidenceGap, Insight, InsightEvidence, ValuationInsight

TRAILING_WINDOW = 3


@dataclass(frozen=True)
class ContextSkipReason:
    """Why a rule produced no Insight for one (topic, period_type) --
    mirrors calculations.py's SkipReason (same "never silently become
    neutral" principle, one layer up: missing evidence must be as visible
    as a missing calculation, not indistinguishable from a rule that ran
    and concluded nothing noteworthy).

    `reason_code`/`metric`/`available_observations`/`required_observations`
    are Milestone 12.1 additions. They default because this class has one
    real construction site today (`_insufficient_history_reason`, always
    "insufficient_history") plus existing test fixtures that construct it
    with only (topic, period_type, reason) -- the defaults describe that
    one real case honestly, not a placeholder for an unknown one."""

    topic: str  # "revenue_growth" | "margin_trend" | "cash_flow_health"
    period_type: str  # "FY" | "Q"
    reason: str

    reason_code: str = "insufficient_history"
    metric: str = ""
    available_observations: int | None = None
    required_observations: int | None = None

    def to_evidence_gap(self) -> EvidenceGap:
        return EvidenceGap(
            metric=self.metric,
            period_type=self.period_type,
            reason_code=self.reason_code,
            detail=self.reason,
            topic=self.topic,
            available_observations=self.available_observations,
            required_observations=self.required_observations,
        )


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


def _crossed_zero(values: list[float]) -> bool:
    """True if the trailing window contains both a negative and a positive
    value -- the underlying quantity crossed zero somewhere in it, not just
    moved up or down while staying on one side of it.

    This exists to separate two structurally different stories that
    `_classify_direction` alone can't tell apart: a Carvana-shaped
    [-0.20, 0.26, 0.48] and a steady [0.10, 0.20, 0.35] are BOTH
    "increasing" (every delta is positive), but the first is a rebound off
    a contraction and the second is clean acceleration off an already-
    healthy base -- conflating them into identical "accelerating" copy
    overstates the first (see VALIDATION_REPORT.md, Part 3 item 3). Only
    changes wording, never `signal`: a rebound off a decline is still
    genuinely positive news, just a different kind of positive news."""
    has_negative = any(v < 0 for v in values)
    has_positive = any(v > 0 for v in values)
    return has_negative and has_positive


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
            # A calculated metric is only as reported as its least-reported
            # input: a margin built on a derived revenue is derived. `any`,
            # not `all`, for that reason. No rule below reads this flag --
            # it exists so the frontend can mark the number (M15.8), which
            # is what keeps M15.7 an evidence change and not a logic change.
            derived=any(i.derived for i in f.inputs),
        )
        for f in facts
    )


def _es(formatted: str) -> str:
    """Swap English number separators for Spanish ones: 1,234.5 -> 1.234,5.
    Done as a post-format swap rather than via `locale`, which is
    process-global, environment-dependent, and would make this module's
    output depend on the machine it runs on -- unacceptable for a pipeline
    whose whole point is reproducible artifacts."""
    return formatted.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


# "FY"/"Q" are internal period_type keys, not display text -- these read
# naturally inside a Spanish sentence ("los últimos 3 períodos anuales").
_PERIOD_TYPE_LABEL = {"FY": "anuales", "Q": "trimestrales"}


def _period_label(period_type: str) -> str:
    return _PERIOD_TYPE_LABEL.get(period_type, period_type)


def _period_tag(fact: CalculatedMetric) -> str:
    """How one period in a trailing window is identified to the reader.

    Every value in a sequence carries its own tag because a trailing window
    is NOT necessarily consecutive: cash-flow metrics in particular survive
    as a discrete quarter only for Q1 of each year (most filers report Q2/Q3
    only as YTD cumulative, and calculations.py refuses to derive a quarter
    by subtraction -- see its intentional_not_derived detection). META's
    three most recent quarterly FCF points are Q1-2024, Q1-2025 and
    Q1-2026, a year apart each. Printing those under "los últimos 3
    períodos trimestrales" implied three consecutive quarters and was
    genuinely misleading, so the periods are now named outright and the
    reader can see the spacing instead of assuming it.

    Quarters are tagged by their real end date rather than a "Q1"/"Q2"
    label: CalculatedMetric carries no fiscal_period, and inferring one
    from the end month would be a calendar guess that is simply wrong for
    any filer whose fiscal year isn't the calendar year."""
    if fact.period_type in ("FY", "instant-FY"):
        return f"FY{fact.fiscal_year}"
    return _format_date(fact.end)


def _format_date(iso: str) -> str:
    parts = iso.split("-")
    return f"{parts[2]}/{parts[1]}/{parts[0]}" if len(parts) == 3 else iso


def _format_ratio_sequence(facts: list[CalculatedMetric]) -> str:
    return " -> ".join(f"{_period_tag(f)} {_es(f'{f.value:.1%}')}" for f in facts)


def _format_usd_sequence(facts: list[CalculatedMetric]) -> str:
    return " -> ".join(f"{_period_tag(f)} ${_es(f'{f.value:,.0f}')}" for f in facts)


def _format_multiple_sequence(facts: list[CalculatedMetric]) -> str:
    return " -> ".join(f"{_period_tag(f)} {_es(f'{f.value:.2f}')}x" for f in facts)


def _insufficient_history_reason(
    calculated_by_metric: dict[str, list[CalculatedMetric]],
    metric_key: str,
    topic: str,
    period_type: str,
    window: int = TRAILING_WINDOW,
    count_period_type: str | None = None,
) -> ContextSkipReason:
    """`period_type` is always what's reported on the ContextSkipReason --
    the outer "FY"/"Q" the rest of the system (Take coverage counting,
    generate_insights) expects. `count_period_type` is what's matched
    against CalculatedMetric.period_type when counting how many periods
    were actually found; these differ for balance-sheet-derived ratios,
    whose CalculatedMetric.period_type is "instant-FY"/"instant-Q" rather
    than "FY"/"Q" (see _INSTANT_PERIOD_TYPE). Defaults to `period_type`,
    preserving existing callers' behavior exactly."""
    match_period_type = count_period_type if count_period_type is not None else period_type
    found = len([f for f in calculated_by_metric.get(metric_key, []) if f.period_type == match_period_type])
    return ContextSkipReason(
        topic=topic,
        period_type=period_type,
        reason=f"historial insuficiente para {metric_key}: se encontraron {found} de los {window} períodos "
               f"{_period_label(period_type)} requeridos",
        reason_code="insufficient_history",
        metric=metric_key,
        available_observations=found,
        required_observations=window,
    )


# Balance-sheet metrics are "instant" facts (a point-in-time snapshot, not
# a duration) -- normalize.py tags them "instant-FY"/"instant-Q" rather
# than plain "FY"/"Q" (see normalize.py's instant-vs-duration period
# classification). The two balance-sheet rules below translate through
# this map internally so the rest of the module (Insight.period_type,
# ContextSkipReason.period_type, generate_insights' "FY"/"Q" loop) never
# has to know the difference.
_INSTANT_PERIOD_TYPE = {"FY": "instant-FY", "Q": "instant-Q"}


# --- Layer 2: copy lookup tables ----------------------------------------
#
# Keyed by (direction, crossed_zero) -- crossed_zero=True entries exist for
# every direction so these stay total functions (no KeyError risk) even
# though some combinations are structurally unreachable given how
# `_classify_direction` and `_crossed_zero` are defined (e.g. "flat"
# requires every value identical, so it can never also cross zero) --
# those just reuse the crossed_zero=False copy since there's no distinct
# story to tell. "increasing"/"decreasing" are where crossing zero changes
# the honest headline: a rebound off a decline, or a decline into negative
# territory, not the same as sustained direction on one side of zero.

_GROWTH_TREND_COPY = {
    ("increasing", False): ("positive", "El crecimiento de ingresos se está acelerando"),
    ("increasing", True): ("positive", "El crecimiento de ingresos se está recuperando de una caída previa"),
    ("decreasing", False): ("warning", "El crecimiento de ingresos se está desacelerando"),
    ("decreasing", True): ("warning", "El crecimiento de ingresos pasó a ser negativo"),
    ("flat", False): ("neutral", "El crecimiento de ingresos se mantiene estable"),
    ("flat", True): ("neutral", "El crecimiento de ingresos se mantiene estable"),
    ("mixed", False): ("neutral", "La tendencia del crecimiento de ingresos es mixta"),
    ("mixed", True): ("neutral", "La tendencia del crecimiento de ingresos es mixta"),
}

_MARGIN_TREND_COPY = {
    ("increasing", False): ("positive", "El margen bruto se está expandiendo"),
    ("increasing", True): ("positive", "El margen bruto se está recuperando de una caída previa"),
    ("decreasing", False): ("warning", "El margen bruto se está comprimiendo"),
    ("decreasing", True): ("warning", "El margen bruto pasó a ser negativo"),
    ("flat", False): ("neutral", "El margen bruto se mantiene estable"),
    ("flat", True): ("neutral", "El margen bruto se mantiene estable"),
    ("mixed", False): ("neutral", "La tendencia del margen bruto es mixta"),
    ("mixed", True): ("neutral", "La tendencia del margen bruto es mixta"),
}

# Keyed by (is_healthy: current FCF >= 0, direction, crossed_zero). Several
# (is_healthy, direction, crossed_zero) combinations are structurally
# unreachable -- e.g. (True, "decreasing", True) would need a monotonically
# non-increasing sequence that ends non-negative after having been
# negative, which is impossible -- included anyway for the same
# total-function reason as above.
_FCF_HEALTH_COPY = {
    (True, "increasing", False): ("positive", "El flujo de caja libre es positivo y está creciendo"),
    (True, "increasing", True): ("positive", "El flujo de caja libre pasó a ser positivo"),
    (True, "decreasing", False): ("warning", "El flujo de caja libre es positivo pero se está reduciendo"),
    (True, "decreasing", True): ("warning", "El flujo de caja libre es positivo pero se está reduciendo"),
    (True, "flat", False): ("positive", "El flujo de caja libre es positivo y estable"),
    (True, "flat", True): ("positive", "El flujo de caja libre es positivo y estable"),
    (True, "mixed", False): ("neutral", "El flujo de caja libre es positivo pero inconsistente"),
    (True, "mixed", True): ("neutral", "El flujo de caja libre es positivo pero inconsistente, incluyendo una caída a terreno negativo"),
    (False, "increasing", False): ("warning", "El flujo de caja libre es negativo pero está mejorando"),
    (False, "increasing", True): ("warning", "El flujo de caja libre es negativo pero está mejorando"),
    (False, "decreasing", False): ("negative", "El flujo de caja libre es negativo y está empeorando"),
    (False, "decreasing", True): ("negative", "El flujo de caja libre pasó a ser negativo"),
    (False, "flat", False): ("negative", "El flujo de caja libre es negativo y estable"),
    (False, "flat", True): ("negative", "El flujo de caja libre es negativo y estable"),
    (False, "mixed", False): ("negative", "El flujo de caja libre es negativo e inconsistente"),
    (False, "mixed", True): ("negative", "El flujo de caja libre es negativo e inconsistente, incluyendo un período de flujo positivo"),
}

# Milestone 07. Keyed by (is_healthy: current ratio >= 1.0, direction) --
# no crossed_zero dimension: a ratio of two typically-positive balance
# sheet quantities doesn't flip sign the way growth rates or FCF can.
# Same shape as _FCF_HEALTH_COPY otherwise, including the same
# structurally-unreachable-but-included-anyway entries (e.g.
# (True, "decreasing") can't literally repeat FCF's crossed_zero
# unreachability argument, but is kept as a total function regardless).
_CURRENT_RATIO_HEALTH_COPY = {
    (True, "increasing"): ("positive", "La liquidez corriente es saludable y está mejorando"),
    (True, "decreasing"): ("warning", "La liquidez corriente es saludable pero se está debilitando"),
    (True, "flat"): ("positive", "La liquidez corriente es saludable y estable"),
    (True, "mixed"): ("neutral", "La liquidez corriente es saludable pero inconsistente"),
    (False, "increasing"): ("warning", "La liquidez corriente está por debajo de 1,0 pero está mejorando"),
    (False, "decreasing"): ("negative", "La liquidez corriente está por debajo de 1,0 y está empeorando"),
    (False, "flat"): ("negative", "La liquidez corriente está por debajo de 1,0 y estable"),
    (False, "mixed"): ("negative", "La liquidez corriente está por debajo de 1,0 e inconsistente"),
}

# Milestone 07. Keyed by direction only -- deliberately NO absolute
# "healthy" threshold here (unlike current ratio's >= 1.0): how much
# leverage is acceptable varies enormously by industry (a utility running
# 70% liabilities-financed is normal; most other industries at 70% is not),
# and asserting a fixed cutoff without evidence would be exactly the kind
# of overclaim DealLens's "never give a stronger conclusion than the
# evidence supports" principle rules out. The one absolute case that IS
# industry-agnostic -- liabilities exceeding assets entirely, i.e. negative
# book equity -- is handled separately in rule_leverage_trend as a distress
# override, not folded into this table.
_LEVERAGE_TREND_COPY = {
    "increasing": ("warning", "El endeudamiento está aumentando"),
    "decreasing": ("positive", "El endeudamiento está disminuyendo"),
    "flat": ("neutral", "El endeudamiento se mantiene estable"),
    "mixed": ("neutral", "La tendencia del endeudamiento es mixta"),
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

    values = [f.value for f in trailing]
    direction = _classify_direction(values)
    signal, headline = _GROWTH_TREND_COPY[(direction, _crossed_zero(values))]
    latest = trailing[-1]

    return Insight(
        topic="revenue_growth",
        metric="revenue_yoy_growth",
        period_type=period_type,
        fiscal_year=latest.fiscal_year,
        end=latest.end,
        signal=signal,
        headline=headline,
        detail=f"Crecimiento interanual de ingresos en los últimos {TRAILING_WINDOW} períodos "
                f"{_period_label(period_type)} con datos: {_format_ratio_sequence(trailing)}",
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

    values = [f.value for f in trailing]
    direction = _classify_direction(values)
    signal, headline = _MARGIN_TREND_COPY[(direction, _crossed_zero(values))]
    latest = trailing[-1]

    return Insight(
        topic="margin_trend",
        metric="gross_margin",
        period_type=period_type,
        fiscal_year=latest.fiscal_year,
        end=latest.end,
        signal=signal,
        headline=headline,
        detail=f"Margen bruto en los últimos {TRAILING_WINDOW} períodos "
                f"{_period_label(period_type)} con datos: {_format_ratio_sequence(trailing)}",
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

    values = [f.value for f in trailing]
    direction = _classify_direction(values)
    latest = trailing[-1]
    is_healthy = latest.value >= 0
    signal, headline = _FCF_HEALTH_COPY[(is_healthy, direction, _crossed_zero(values))]

    return Insight(
        topic="cash_flow_health",
        metric="free_cash_flow",
        period_type=period_type,
        fiscal_year=latest.fiscal_year,
        end=latest.end,
        signal=signal,
        headline=headline,
        detail=f"Flujo de caja libre en los últimos {TRAILING_WINDOW} períodos "
                f"{_period_label(period_type)} con datos: {_format_usd_sequence(trailing)}",
        evidence=_make_evidence(trailing),
    ), None


def rule_current_ratio_health(
    calculated_by_metric: dict[str, list[CalculatedMetric]], period_type: str
) -> tuple[Insight | None, ContextSkipReason | None]:
    instant_period_type = _INSTANT_PERIOD_TYPE[period_type]
    trailing = _trailing_metrics(calculated_by_metric, "current_ratio", instant_period_type)
    if trailing is None:
        return None, _insufficient_history_reason(
            calculated_by_metric, "current_ratio", "current_ratio_health", period_type,
            count_period_type=instant_period_type,
        )

    values = [f.value for f in trailing]
    direction = _classify_direction(values)
    latest = trailing[-1]
    is_healthy = latest.value >= 1.0
    signal, headline = _CURRENT_RATIO_HEALTH_COPY[(is_healthy, direction)]

    return Insight(
        topic="current_ratio_health",
        metric="current_ratio",
        period_type=period_type,
        fiscal_year=latest.fiscal_year,
        end=latest.end,
        signal=signal,
        headline=headline,
        detail=f"Liquidez corriente en los últimos {TRAILING_WINDOW} períodos "
                f"{_period_label(period_type)} con datos: {_format_multiple_sequence(trailing)}",
        evidence=_make_evidence(trailing),
    ), None


def rule_leverage_trend(
    calculated_by_metric: dict[str, list[CalculatedMetric]], period_type: str
) -> tuple[Insight | None, ContextSkipReason | None]:
    instant_period_type = _INSTANT_PERIOD_TYPE[period_type]
    trailing = _trailing_metrics(calculated_by_metric, "leverage_ratio", instant_period_type)
    if trailing is None:
        return None, _insufficient_history_reason(
            calculated_by_metric, "leverage_ratio", "leverage_trend", period_type,
            count_period_type=instant_period_type,
        )

    latest = trailing[-1]

    if latest.value > 1.0:
        # Liabilities exceed assets -- negative book equity. The one
        # absolute, industry-agnostic distress threshold for this
        # dimension (see _LEVERAGE_TREND_COPY's comment): overrides trend
        # entirely, the same way is_healthy gates FCF's signal, because
        # "the company owes more than it owns" isn't a judgment call.
        signal = "negative"
        headline = "Los pasivos superan a los activos: el patrimonio neto es negativo"
    else:
        direction = _classify_direction([f.value for f in trailing])
        signal, headline = _LEVERAGE_TREND_COPY[direction]

    return Insight(
        topic="leverage_trend",
        metric="leverage_ratio",
        period_type=period_type,
        fiscal_year=latest.fiscal_year,
        end=latest.end,
        signal=signal,
        headline=headline,
        detail=f"Ratio de endeudamiento (pasivos / activos) en los últimos {TRAILING_WINDOW} períodos "
                f"{_period_label(period_type)} con datos: {_format_multiple_sequence(trailing)}",
        evidence=_make_evidence(trailing),
    ), None


RuleFn = Callable[[dict[str, list[CalculatedMetric]], str], "tuple[Insight | None, ContextSkipReason | None]"]

RULES: tuple[RuleFn, ...] = (
    rule_revenue_growth_trend,
    rule_gross_margin_trend,
    rule_fcf_health,
    rule_current_ratio_health,
    rule_leverage_trend,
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


# --- Milestone 08: Valuation dimension (architecturally separate) --------
#
# ~3 years of history either track: 12 trailing quarters, or 3 trailing
# fiscal years. Reuses TRAILING_WINDOW's mechanism (_trailing_metrics
# already accepts an explicit `window` override) with a much longer window
# than the 3-period trend window above -- a valuation baseline needs more
# history than "is this quarter better than the last two" does.
_VALUATION_BASELINE_WINDOW = {"FY": 3, "Q": 12}

# A disclosed, adjustable parameter, not a claim about what multiple is
# "right" -- see _classify_valuation_level's docstring.
_VALUATION_DEVIATION_BAND = 0.15

_VALUATION_LEVEL_COPY = {
    "pe_ratio": {
        "high": "El P/E está elevado respecto de su propia historia",
        "fair": "El P/E está en línea con su propia historia",
        "low": "El P/E está deprimido respecto de su propia historia",
    },
    "price_to_book": {
        "high": "El precio/valor libro está elevado respecto de su propia historia",
        "fair": "El precio/valor libro está en línea con su propia historia",
        "low": "El precio/valor libro está deprimido respecto de su propia historia",
    },
    "fcf_yield": {
        "high": "El rendimiento del flujo de caja libre está elevado respecto de su propia historia",
        "fair": "El rendimiento del flujo de caja libre está en línea con su propia historia",
        "low": "El rendimiento del flujo de caja libre está deprimido respecto de su propia historia",
    },
}


def _classify_valuation_level(latest: float, baseline_median: float) -> str:
    """"high"/"fair"/"low" describes where the RATIO'S OWN VALUE sits
    relative to its own trailing median -- deliberately not "cheap"/
    "expensive". Those words would need per-metric inversion: a high P/E is
    rich, but a high FCF yield is CHEAP (FCF yield is fundamental/price;
    P/E and Price-to-Book are price/fundamental) -- exactly the kind of
    asymmetric, easy-to-get-backwards-for-one-of-three formula this project
    has spent this whole phase hunting down elsewhere (Leverage Ratio vs.
    Debt-to-Equity's sign flip, is a direct precedent). Keeping this
    function purely about the number, and letting each metric's own copy
    table (_VALUATION_LEVEL_COPY) supply the interpretation, means there is
    nothing here that can be backwards for one specific metric.

    `_VALUATION_DEVIATION_BAND` (15%) is a disclosed, adjustable parameter,
    not a claim about what multiple is objectively "right" for this
    company -- the whole point of comparing to the company's OWN history
    is to avoid asserting a universal, cross-company threshold (see
    Milestone 08's design discussion: DealLens is not a licensed investment
    adviser)."""
    if baseline_median == 0:
        return "fair"
    deviation = (latest - baseline_median) / baseline_median
    if deviation > _VALUATION_DEVIATION_BAND:
        return "high"
    if deviation < -_VALUATION_DEVIATION_BAND:
        return "low"
    return "fair"


def _valuation_rule(
    calculated_by_metric: dict[str, list[CalculatedMetric]],
    period_type: str,
    metric_key: str,
    topic: str,
) -> tuple[ValuationInsight | None, ContextSkipReason | None]:
    window = _VALUATION_BASELINE_WINDOW[period_type]
    trailing = _trailing_metrics(calculated_by_metric, metric_key, period_type, window=window)
    if trailing is None:
        return None, _insufficient_history_reason(calculated_by_metric, metric_key, topic, period_type, window=window)

    values = [f.value for f in trailing]
    latest = trailing[-1]
    baseline_median = statistics.median(values)
    level = _classify_valuation_level(latest.value, baseline_median)
    headline = _VALUATION_LEVEL_COPY[metric_key][level]
    # Same honesty issue as the Fundamentals sequences: the baseline window
    # is the `window` most recent periods WITH DATA, which for a sparse
    # metric need not be consecutive. The anchor period is named so the
    # reader knows exactly what the latest figure refers to.
    detail = (f"{latest.label} a {_period_tag(latest)}: {_es(f'{latest.value:.2f}')}x vs. mediana de "
              f"{window} períodos con datos de {_es(f'{baseline_median:.2f}')}x")
    if metric_key == "fcf_yield":
        detail += (" (un rendimiento de flujo de caja libre más alto generalmente refleja un precio relativo "
                   "más bajo, a diferencia del P/E o el precio/valor libro)")

    return ValuationInsight(
        topic=topic,
        metric=metric_key,
        period_type=period_type,
        fiscal_year=latest.fiscal_year,
        end=latest.end,
        level=level,
        headline=headline,
        detail=detail,
        evidence=_make_evidence(trailing),
    ), None


def rule_pe_valuation(
    calculated_by_metric: dict[str, list[CalculatedMetric]], period_type: str
) -> tuple[ValuationInsight | None, ContextSkipReason | None]:
    return _valuation_rule(calculated_by_metric, period_type, "pe_ratio", "pe_valuation")


def rule_pb_valuation(
    calculated_by_metric: dict[str, list[CalculatedMetric]], period_type: str
) -> tuple[ValuationInsight | None, ContextSkipReason | None]:
    return _valuation_rule(calculated_by_metric, period_type, "price_to_book", "pb_valuation")


def rule_fcf_yield_valuation(
    calculated_by_metric: dict[str, list[CalculatedMetric]], period_type: str
) -> tuple[ValuationInsight | None, ContextSkipReason | None]:
    return _valuation_rule(calculated_by_metric, period_type, "fcf_yield", "fcf_yield_valuation")


ValuationRuleFn = Callable[
    [dict[str, list[CalculatedMetric]], str], "tuple[ValuationInsight | None, ContextSkipReason | None]"
]

VALUATION_RULES: tuple[ValuationRuleFn, ...] = (
    rule_pe_valuation,
    rule_pb_valuation,
    rule_fcf_yield_valuation,
)


def generate_valuation_insights(
    calculated_by_metric: dict[str, list[CalculatedMetric]],
) -> tuple[list[ValuationInsight], list[ContextSkipReason]]:
    """Run every valuation rule for every period type. Architecturally
    separate from generate_insights on purpose (see module docstring,
    Milestone 08): Valuation is an independent analytical dimension, not
    folded into Fundamentals. Returns ValuationInsight objects, which
    cannot be passed to take.synthesize_take -- a type mismatch, not just a
    convention, makes it structurally impossible for Valuation to leak
    into verdict_score."""
    insights: list[ValuationInsight] = []
    skipped: list[ContextSkipReason] = []
    for period_type in _INSIGHT_PERIOD_TYPES:
        for rule in VALUATION_RULES:
            insight, skip = rule(calculated_by_metric, period_type)
            if insight is not None:
                insights.append(insight)
            if skip is not None:
                skipped.append(skip)
    return insights, skipped
