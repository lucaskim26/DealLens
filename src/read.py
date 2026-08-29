"""Milestone 12.2: DealLens Read, a deterministic interpretive layer above
Business Quality, Valuation, Synthesis, and the structured evidence gaps
Milestone 12.1 started persisting.

Read does not discover new information. `headline` is always exactly
`SynthesisResult.label`, unmodified -- Read never re-runs or re-derives the
Business Quality x Valuation intersection; that logic lives exactly once,
in src/synthesis.py's `_compose_label`. Read's only new contribution is the
evidence-quality layer around that headline: `evidence_status` (coverage,
mechanically composed from counts Synthesis already carries) and `caveats`
(plain-language sentences explaining why a topic's evidence is incomplete).

The "alert fatigue" problem and its fix: a single company can have dozens
of period-level EvidenceGaps for one metric (CVNA has 52 across its three
valuation metrics) -- far too many to surface individually. Read never
looks at period-level gaps directly; it only elevates them through a
topic-level gap that already exists (one per (topic, period_type) that
failed to produce an Insight/ValuationInsight), and even then collapses
all matching period-level gaps for that exact (metric, period_type) into a
single sentence naming the DOMINANT root cause, never a list. When no
period-level gap exists to explain a shortfall further (the "invisible
gap" case found during 12.1 -- KO's leverage_ratio, CVNA's most recent
quarterly EPS), Read says only what's on record: the count shortfall
alone, never a guessed cause.
"""

from __future__ import annotations

from collections import Counter

from .models import DealLensRead, EvidenceGap, SynthesisResult

# Human-readable labels for the metric keys that can appear on a
# topic-level EvidenceGap -- see context.py's rule_* functions and
# _valuation_rule for the exhaustive set of metric_key values that ever
# reach _insufficient_history_reason. Falls back to the raw key for
# anything not listed, rather than raising -- never let an unrecognized
# metric block a caveat from being produced.
_METRIC_LABEL = {
    "revenue_yoy_growth": "Crecimiento de ingresos",
    "gross_margin": "Margen bruto",
    "free_cash_flow": "Flujo de caja",
    "current_ratio": "Liquidez corriente",
    "leverage_ratio": "Endeudamiento",
    "pe_ratio": "P/E",
    "price_to_book": "Precio/valor libro",
    "fcf_yield": "Rendimiento de flujo de caja libre",
}

# One phrase per EvidenceGap.reason_code, used only when a period-level
# gap for the SAME (metric, period_type) as a shortfall actually exists --
# never invented when no such record exists. "insufficient_history" is
# deliberately absent: a period-level gap is never itself
# "insufficient_history" (only a topic-level aggregate can be), so it can
# never be the dominant cause of another gap.
_ROOT_CAUSE_PHRASE = {
    "intentional_not_derived": "DealLens no convierte datos de flujo de caja acumulados del año en trimestres discretos",
    "invalid_metric_condition": "la métrica estuvo matemáticamente indefinida durante buena parte de la historia de la empresa",
    "missing_dependency": "no se pudo emparejar de forma confiable una cifra complementaria requerida en muchos períodos",
    "source_data_missing": "el dato subyacente no fue reportado en muchos períodos",
}


def _metric_label(metric: str) -> str:
    return _METRIC_LABEL.get(metric, metric)


def _caveat_for_topic_gap(topic_gap: EvidenceGap, period_level_gaps: list[EvidenceGap]) -> str:
    """One caveat sentence for one topic-level gap. The join against
    period_level_gaps is deliberately narrow -- same metric AND same
    period_type as the topic gap -- so a Q-level shortfall is never
    explained by FY-only causes or vice versa."""
    label = _metric_label(topic_gap.metric)

    if topic_gap.reason_code != "insufficient_history":
        # Every topic-level gap produced as of Milestone 12.2 is
        # insufficient_history (the only real call site,
        # context._insufficient_history_reason). This branch exists so a
        # future topic-level reason_code still produces a sentence instead
        # of silently falling through.
        return f"{label}: {topic_gap.detail}"

    base = (
        f"{label} requiere {topic_gap.required_observations} observaciones históricas para poder "
        f"compararse; actualmente sólo hay {topic_gap.available_observations} disponibles"
    )

    matching = [
        g for g in period_level_gaps
        if g.metric == topic_gap.metric and g.period_type == topic_gap.period_type
    ]
    if not matching:
        return base + "."

    dominant_code, _count = Counter(g.reason_code for g in matching).most_common(1)[0]
    phrase = _ROOT_CAUSE_PHRASE.get(dominant_code)
    if phrase is None:
        return base + "."
    return f"{base}, principalmente porque {phrase}."


def _evidence_status(synthesis: SynthesisResult) -> str:
    parts: list[str] = []
    if synthesis.business_quality is not None:
        bq = synthesis.business_quality
        parts.append(f"Calidad del negocio basada en {bq.dimensions_available} de {bq.dimensions_expected} dimensiones.")
    if synthesis.valuation is not None:
        val = synthesis.valuation
        parts.append(f"Valuación basada en {val.metrics_available} de {val.metrics_expected} métricas.")
    return " ".join(parts) if parts else "No hay evidencia disponible en ninguno de los dos ejes para este período."


def generate_read(
    synthesis: SynthesisResult | None,
    topic_level_gaps: list[EvidenceGap],
    period_level_gaps: list[EvidenceGap],
    period_type: str,
) -> DealLensRead | None:
    """One period's Read. None exactly when `synthesis` is None -- Read
    never exists without Synthesis existing first, mirroring
    `synthesize`'s own "neither axis has evidence" guard."""
    if synthesis is None:
        return None

    period_topic_gaps = [g for g in topic_level_gaps if g.period_type == period_type]
    caveats = tuple(_caveat_for_topic_gap(gap, period_level_gaps) for gap in period_topic_gaps)

    return DealLensRead(
        period_type=synthesis.period_type,
        fiscal_year=synthesis.fiscal_year,
        end=synthesis.end,
        synthesis=synthesis,
        headline=synthesis.label,
        evidence_status=_evidence_status(synthesis),
        caveats=caveats,
    )


def generate_reads_all(
    synthesis_by_period: dict[str, SynthesisResult],
    topic_level_gaps: list[EvidenceGap],
    period_level_gaps: list[EvidenceGap],
) -> dict[str, DealLensRead]:
    """Mirrors synthesize_all's shape: {"FY": DealLensRead, "Q":
    DealLensRead} -- a period_type with no Synthesis is simply absent."""
    results: dict[str, DealLensRead] = {}
    for period_type in ("FY", "Q"):
        read = generate_read(synthesis_by_period.get(period_type), topic_level_gaps, period_level_gaps, period_type)
        if read is not None:
            results[period_type] = read
    return results
