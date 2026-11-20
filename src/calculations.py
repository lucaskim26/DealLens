"""Derive margins, YoY growth, and free cash flow from NormalizedFacts.

This module is pure computation: it only consumes `dict[str, list[NormalizedFact]]`
(the output of normalize.py's normalize_all) and produces CalculatedMetric
records. It never touches raw SEC data or performs I/O.

Two rules apply throughout, both carried over from the ingestion milestone's
"never invent, never silently substitute" principle:

1. Exact period matching. A margin or FCF figure combines two different
   NormalizedFacts (e.g. gross_profit and revenue); they are only combined
   when they share the identical (period_type, start, end) -- never "most
   recent of each," which could silently pair mismatched periods (e.g. FY
   revenue against a stray quarterly gross profit). YoY growth combines two
   facts of the same period_type exactly one fiscal year apart, matched by
   `fiscal_period` + `fiscal_year` (the filer's own labels, derived in
   normalize.py rule 5) -- NOT by the period's own (month, day) of `end`.
   An earlier version matched on (month, day), which works for a filer
   whose period-end dates are fixed calendar dates but silently never
   matches for any filer on a 52/53-week fiscal calendar (period-end dates
   shift by a few days every year -- Apple, and many other large filers):
   validated against Apple, that version produced zero YoY growth results
   across its entire 19-year history. A fact with `fiscal_period is None`
   (normalize.py couldn't determine it reliably) is excluded from matching
   outright, with a stated reason, rather than matched on a guess.
   Whenever a match isn't available, the period is skipped and recorded
   with a reason -- nothing is estimated or interpolated.

2. Zero/negative denominator guards. A margin or growth rate divided by
   zero is undefined, not infinite or zero; a YoY growth rate against a
   non-positive prior-year value isn't a meaningful percentage. Both are
   skipped with an explicit reason rather than computed into a nonsensical
   number.

CapEx sign handling: the XBRL "PaymentsToAcquire..." concepts CapEx is
sourced from are defined as a positive cash-outflow magnitude (confirmed
during the ingestion milestone's audit), so FCF = CFO - CapEx. This module
does not trust that convention blindly: it uses abs(capex_value) so that if
a filer ever reports CapEx as a negative number in the raw data, FCF still
correctly subtracts the outflow instead of silently adding it (which would
inflate FCF). Whenever that sign anomaly is encountered, it's recorded as a
warning rather than silently corrected without a trace.
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import CalculatedMetric, CalculationInput, EvidenceGap, NormalizedFact


@dataclass(frozen=True)
class SkipReason:
    """Why one attempted calculation, for one specific period, produced no
    CalculatedMetric. `reason`/`metric`/`period_label` are the original
    Milestone 02 fields, unchanged. `reason_code` and the fields below are
    Milestone 12.1 additions carrying the same cause in structured form --
    see `EvidenceGap`'s docstring for what each `reason_code` means and
    which fields it populates. Every call site sets `reason_code` and
    `period_type` explicitly; they have no default because every one of
    this class's ~18 real construction sites already knows both precisely
    -- there's no case where "unknown" would be honest here."""

    metric: str  # the CalculatedMetric key being attempted, e.g. "gross_margin"
    period_label: str  # human-readable period, e.g. "FY2016" or "Q 2020-06-30"
    reason: str
    reason_code: str
    period_type: str  # "FY" | "Q" -- translated from instant-FY/instant-Q, see _skip_period_type

    # Milestone 16.1. The ISO period end, carried so a consumer can join
    # this gap to the series it explains without parsing `period_label`.
    # See EvidenceGap.end for why the label cannot serve as the key.
    end: str | None = None
    source_system: str | None = None
    missing_input: str | None = None
    observed_value: float | None = None
    condition: str | None = None
    available_alternative: str | None = None  # intentional_not_derived only, added Milestone 12.2

    def to_evidence_gap(self) -> EvidenceGap:
        return EvidenceGap(
            metric=self.metric,
            period_type=self.period_type,
            reason_code=self.reason_code,
            detail=self.reason,
            period_label=self.period_label,
            end=self.end,
            source_system=self.source_system,
            missing_input=self.missing_input,
            observed_value=self.observed_value,
            condition=self.condition,
            available_alternative=self.available_alternative,
        )


def _period_label(fact: NormalizedFact) -> str:
    if fact.period_type in ("FY", "instant-FY"):
        return f"FY{fact.fiscal_year}"
    return f"{fact.period_type} {fact.end}"


def _skip_period_type(period_type: str) -> str:
    """Translates instant-FY/instant-Q (balance-sheet facts) to plain
    FY/Q for EvidenceGap.period_type -- the same translation context.py's
    rules already apply for everything downstream of here (see
    context._INSTANT_PERIOD_TYPE), kept consistent rather than leaking the
    instant/duration distinction into a field other layers assume is only
    ever "FY" or "Q"."""
    if period_type in ("FY", "instant-FY"):
        return "FY"
    return "Q"


def _make_input(fact: NormalizedFact) -> CalculationInput:
    return CalculationInput(
        metric=fact.metric,
        period_type=fact.period_type,
        fiscal_year=fact.fiscal_year,
        end=fact.end,
        value=fact.value,
        revision_type=fact.revision_type,
        derived=fact.derivation is not None,
    )


def _index_by_period(facts: list[NormalizedFact]) -> dict[tuple, NormalizedFact]:
    """(period_type, start, end) -> fact. Safe because normalize.py already
    guarantees at most one fact per (concept, start, end) per metric."""
    return {(f.period_type, f.start, f.end): f for f in facts}


def compute_margin(
    facts_by_metric: dict[str, list[NormalizedFact]],
    numerator_key: str,
    denominator_key: str,
    metric_key: str,
    label: str,
) -> tuple[list[CalculatedMetric], list[SkipReason]]:
    """A margin = numerator / denominator, only for periods where both
    metrics report the exact same (period_type, start, end)."""
    numerator_facts = facts_by_metric.get(numerator_key, [])
    denominator_index = _index_by_period(facts_by_metric.get(denominator_key, []))

    results: list[CalculatedMetric] = []
    skipped: list[SkipReason] = []

    for num_fact in sorted(numerator_facts, key=lambda f: (f.end, f.period_type)):
        key = (num_fact.period_type, num_fact.start, num_fact.end)
        den_fact = denominator_index.get(key)
        if den_fact is None:
            skipped.append(SkipReason(
                metric=metric_key,
                period_label=_period_label(num_fact),
                end=num_fact.end,
                reason=f"no matching {denominator_key} for this exact period",
                reason_code="missing_dependency",
                period_type=_skip_period_type(num_fact.period_type),
                missing_input=denominator_key,
            ))
            continue
        if den_fact.value == 0:
            skipped.append(SkipReason(
                metric=metric_key,
                period_label=_period_label(num_fact),
                end=num_fact.end,
                reason=f"{denominator_key} is zero; margin undefined",
                reason_code="invalid_metric_condition",
                period_type=_skip_period_type(num_fact.period_type),
                condition="zero_denominator",
                observed_value=den_fact.value,
            ))
            continue

        results.append(CalculatedMetric(
            metric=metric_key,
            label=label,
            period_type=num_fact.period_type,
            fiscal_year=num_fact.fiscal_year,
            end=num_fact.end,
            value=num_fact.value / den_fact.value,
            unit="ratio",
            inputs=(_make_input(num_fact), _make_input(den_fact)),
        ))

    return results, skipped


def compute_all_margins(
    facts_by_metric: dict[str, list[NormalizedFact]],
) -> tuple[list[CalculatedMetric], list[SkipReason]]:
    specs = [
        ("gross_profit", "revenue", "gross_margin", "Margen bruto"),
        ("operating_income", "revenue", "operating_margin", "Margen operativo"),
        ("net_income", "revenue", "net_income_margin", "Margen neto"),
    ]
    results: list[CalculatedMetric] = []
    skipped: list[SkipReason] = []
    for numerator_key, denominator_key, metric_key, label in specs:
        r, s = compute_margin(facts_by_metric, numerator_key, denominator_key, metric_key, label)
        results.extend(r)
        skipped.extend(s)
    return results, skipped


def compute_all_balance_sheet_ratios(
    facts_by_metric: dict[str, list[NormalizedFact]],
) -> tuple[list[CalculatedMetric], list[SkipReason]]:
    """Milestone 07: Current Ratio and Leverage Ratio -- both instant
    (balance-sheet) facts divided by another instant fact from the same
    period, so `compute_margin`'s exact-period-match + zero-denominator
    guard applies unchanged despite the name; kept as a separate function
    from compute_all_margins purely for naming clarity (these aren't
    income-statement margins)."""
    specs = [
        ("current_assets", "current_liabilities", "current_ratio", "Liquidez corriente"),
        ("total_liabilities", "total_assets", "leverage_ratio", "Ratio de endeudamiento"),
    ]
    results: list[CalculatedMetric] = []
    skipped: list[SkipReason] = []
    for numerator_key, denominator_key, metric_key, label in specs:
        r, s = compute_margin(facts_by_metric, numerator_key, denominator_key, metric_key, label)
        results.extend(r)
        skipped.extend(s)
    return results, skipped


# YoY growth is only computed for these period types -- FY and discrete
# quarters. YTD-cumulative periods are intentionally excluded: comparing
# e.g. YTD-9M growth is still meaningful in principle, but wasn't asked
# for here and mixing it in would clutter the "quarterly" story.
_YOY_ELIGIBLE_PERIOD_TYPES = ("FY", "Q")


def _yoy_key(fact: NormalizedFact) -> tuple | None:
    """(period_type, fiscal_period, fiscal_year) -- the filer's own labels,
    not calendar dates. None if `fiscal_period` is unavailable (normalize.py
    couldn't reliably determine it -- see rule 5), in which case the fact
    is excluded from YoY matching entirely rather than matched on a guess."""
    if fact.fiscal_period is None:
        return None
    return (fact.period_type, fact.fiscal_period, fact.fiscal_year)


def compute_yoy_growth(
    facts_by_metric: dict[str, list[NormalizedFact]],
    metric_key: str = "revenue",
    label: str = "Revenue",
) -> tuple[list[CalculatedMetric], list[SkipReason]]:
    """YoY growth = (current - prior) / prior, matched by the SAME
    period_type exactly one fiscal year apart (FY vs FY, or the same
    fiscal quarter a year earlier, by the filer's own label) -- never FY
    vs Q."""
    facts = facts_by_metric.get(metric_key, [])
    eligible = [f for f in facts if f.period_type in _YOY_ELIGIBLE_PERIOD_TYPES]
    # Defence in depth against a label collision.
    #
    # `index[key] = f` on its own lets the LAST fact silently win when two
    # periods carry the same label, and the displaced fact is then compared
    # against the wrong quarter. That was a live bug: AT&T's YoY for the
    # quarter ending 2022-06-30 was measured against 2021-09-30 rather than
    # 2021-06-30, because SEC tagged the September quarter "Q2".
    #
    # normalize.suppress_ambiguous_fiscal_periods now clears those labels at
    # the source, so nothing should reach here ambiguous. This stays anyway:
    # the failure mode is a wrong number that looks entirely ordinary, and
    # the cost of catching it twice is a few lines. On a collision BOTH
    # facts are excluded -- picking first or last is choosing which of two
    # contradictory labels to believe, with nothing to justify the choice.
    index: dict[tuple, NormalizedFact] = {}
    ambiguous_keys: set[tuple] = set()
    for f in eligible:
        key = _yoy_key(f)
        if key is None:
            continue
        seen = index.get(key)
        if seen is not None and (seen.start, seen.end) != (f.start, f.end):
            ambiguous_keys.add(key)
        index[key] = f
    for key in ambiguous_keys:
        del index[key]

    result_metric = f"{metric_key}_yoy_growth"
    result_label = f"Crecimiento interanual de {label.lower()}"

    results: list[CalculatedMetric] = []
    skipped: list[SkipReason] = []

    for current in sorted(eligible, key=lambda f: (f.end, f.period_type)):
        key = _yoy_key(current)
        if key is not None and key in ambiguous_keys:
            skipped.append(SkipReason(
                metric=result_metric,
                period_label=_period_label(current),
                end=current.end,
                reason=(
                    "two different periods carry this same fiscal-period label, "
                    "so it cannot identify a prior-year comparable"
                ),
                reason_code="missing_dependency",
                period_type=_skip_period_type(current.period_type),
                missing_input="trustworthy_fiscal_period_label",
            ))
            continue
        if key is None:
            skipped.append(SkipReason(
                metric=result_metric,
                period_label=_period_label(current),
                end=current.end,
                reason="fiscal period label unavailable for this period; cannot reliably match a prior-year comparable",
                reason_code="missing_dependency",
                period_type=_skip_period_type(current.period_type),
                missing_input="trustworthy_fiscal_period_label",
            ))
            continue

        period_type, fiscal_period, fiscal_year = key
        prior = index.get((period_type, fiscal_period, fiscal_year - 1))

        if prior is None:
            skipped.append(SkipReason(
                metric=result_metric,
                period_label=_period_label(current),
                end=current.end,
                reason=f"no comparable {period_type} period found for {fiscal_year - 1}",
                reason_code="source_data_missing",
                period_type=_skip_period_type(current.period_type),
                source_system="sec_xbrl",
                missing_input=metric_key,
            ))
            continue
        if prior.value == 0:
            skipped.append(SkipReason(
                metric=result_metric,
                period_label=_period_label(current),
                end=current.end,
                reason="prior-year value is zero; growth undefined",
                reason_code="invalid_metric_condition",
                period_type=_skip_period_type(current.period_type),
                condition="zero_prior_value",
                observed_value=prior.value,
            ))
            continue
        if prior.value < 0:
            skipped.append(SkipReason(
                metric=result_metric,
                period_label=_period_label(current),
                end=current.end,
                reason="prior-year value is negative; percentage growth not meaningful",
                reason_code="invalid_metric_condition",
                period_type=_skip_period_type(current.period_type),
                condition="negative_prior_value",
                observed_value=prior.value,
            ))
            continue

        results.append(CalculatedMetric(
            metric=result_metric,
            label=result_label,
            period_type=current.period_type,
            fiscal_year=current.fiscal_year,
            end=current.end,
            value=(current.value - prior.value) / prior.value,
            unit="ratio",
            inputs=(_make_input(current), _make_input(prior)),
        ))

    return results, skipped


def compute_free_cash_flow(
    facts_by_metric: dict[str, list[NormalizedFact]],
) -> tuple[list[CalculatedMetric], list[SkipReason], list[str]]:
    """FCF = Cash Flow from Operations - CapEx, matched on the exact same
    (period_type, start, end). CapEx is used as abs(value): it's defined as
    a positive outflow magnitude, but a negative raw value is defended
    against rather than trusted, since `CFO - (-capex)` would silently
    inflate FCF instead of subtracting the outflow."""
    cfo_facts = facts_by_metric.get("cash_flow_from_operations", [])
    capex_index = _index_by_period(facts_by_metric.get("capital_expenditures", []))

    results: list[CalculatedMetric] = []
    skipped: list[SkipReason] = []
    warnings: list[str] = []

    for cfo_fact in sorted(cfo_facts, key=lambda f: (f.end, f.period_type)):
        key = (cfo_fact.period_type, cfo_fact.start, cfo_fact.end)
        capex_fact = capex_index.get(key)
        if capex_fact is None:
            skipped.append(SkipReason(
                metric="free_cash_flow",
                period_label=_period_label(cfo_fact),
                end=cfo_fact.end,
                reason="no matching capital_expenditures for this exact period",
                reason_code="missing_dependency",
                period_type=_skip_period_type(cfo_fact.period_type),
                missing_input="capital_expenditures",
            ))
            continue

        capex_magnitude = abs(capex_fact.value)
        if capex_fact.value < 0:
            warnings.append(
                f"free_cash_flow {_period_label(cfo_fact)}: capital_expenditures reported as "
                f"a negative value ({capex_fact.value:,}); used abs() = {capex_magnitude:,} as "
                f"the outflow magnitude so FCF was not accidentally inflated."
            )

        results.append(CalculatedMetric(
            metric="free_cash_flow",
            label="Flujo de caja libre",
            period_type=cfo_fact.period_type,
            fiscal_year=cfo_fact.fiscal_year,
            end=cfo_fact.end,
            value=cfo_fact.value - capex_magnitude,
            unit="USD",
            inputs=(_make_input(cfo_fact), _make_input(capex_fact)),
        ))

    return results, skipped, warnings


# Milestone 12.2 (intentional_not_derived sub-step): the same mapping
# normalize.py's own YTD bucketing already uses (see normalize.py's
# _YTD_H1_DAYS/_YTD_9M_DAYS and its "YTD periods are kept in their own
# bucket and are never treated as, or merged into, a discrete quarter"
# rule) -- reused here, not redefined, so this detector and normalize.py
# can never silently drift apart on which quarter a YTD bucket implies.
_YTD_TO_DISCRETE_QUARTER = {"YTD-H1": "Q2", "YTD-9M": "Q3"}


def detect_ytd_only_periods(
    facts_by_metric: dict[str, list[NormalizedFact]],
    metric_key: str,
) -> list[SkipReason]:
    """Detects a discrete quarter DealLens deliberately did not derive,
    even though a YTD-cumulative fact covering it does exist -- distinct
    from "missing_dependency"/"source_data_missing" (nothing usable
    exists) because real, usable data exists here; DealLens's own design
    just declines to subtract a prior discrete quarter from a YTD
    cumulative figure to back one out (see this module's docstring rule 1
    and normalize.py's YTD-bucketing rule: deriving Q2 = YTD_H1 - Q1 risks
    silently propagating a restatement in either operand into a number
    that looks like an ordinary discrete-quarter fact).

    Only reports a gap when BOTH the YTD fact's own fiscal_period is
    trustworthy (not None -- same "never match on a guess" rule Step 1's
    YoY matching already applies) AND no discrete "Q" fact for that exact
    (fiscal_year, fiscal_period) exists; if a filer tags both, as most do,
    there is nothing to report."""
    facts = facts_by_metric.get(metric_key, [])
    discrete_quarters = {
        (f.fiscal_year, f.fiscal_period)
        for f in facts
        if f.period_type == "Q" and f.fiscal_period is not None
    }

    gaps: list[SkipReason] = []
    for f in facts:
        expected_fp = _YTD_TO_DISCRETE_QUARTER.get(f.period_type)
        if expected_fp is None or f.fiscal_period != expected_fp:
            continue
        if (f.fiscal_year, expected_fp) in discrete_quarters:
            continue
        gaps.append(SkipReason(
            metric=metric_key,
            period_label=f"Q {f.end}",
            end=f.end,
            reason=(
                f"a {f.period_type} cumulative figure exists ({f.value:,.0f}) for this period, but "
                f"DealLens does not derive a discrete {expected_fp} value from it -- see calculations.py"
            ),
            reason_code="intentional_not_derived",
            period_type="Q",
            available_alternative=f"{f.period_type} cumulative value {f.value:,.0f} (end {f.end})",
        ))
    return gaps


def detect_all_ytd_only_periods(facts_by_metric: dict[str, list[NormalizedFact]]) -> list[SkipReason]:
    """Runs detect_ytd_only_periods for every metric key present in
    facts_by_metric, not a hardcoded subset -- any metric with a
    YTD-H1/YTD-9M bucket gets this check automatically (cash-flow-statement
    items are the common real-world case, since GAAP interim cash-flow
    statements are conventionally cumulative, but this makes no assumption
    about which metric keys that applies to)."""
    gaps: list[SkipReason] = []
    for metric_key in facts_by_metric:
        gaps.extend(detect_ytd_only_periods(facts_by_metric, metric_key))
    return gaps


def calculate_all(
    facts_by_metric: dict[str, list[NormalizedFact]],
) -> tuple[list[CalculatedMetric], list[SkipReason], list[str]]:
    """Run every calculation. Returns (results, skipped, warnings)."""
    results: list[CalculatedMetric] = []
    skipped: list[SkipReason] = []
    warnings: list[str] = []

    margin_results, margin_skipped = compute_all_margins(facts_by_metric)
    results.extend(margin_results)
    skipped.extend(margin_skipped)

    ratio_results, ratio_skipped = compute_all_balance_sheet_ratios(facts_by_metric)
    results.extend(ratio_results)
    skipped.extend(ratio_skipped)

    yoy_results, yoy_skipped = compute_yoy_growth(facts_by_metric, "revenue", "Ingresos")
    results.extend(yoy_results)
    skipped.extend(yoy_skipped)

    fcf_results, fcf_skipped, fcf_warnings = compute_free_cash_flow(facts_by_metric)
    results.extend(fcf_results)
    skipped.extend(fcf_skipped)
    warnings.extend(fcf_warnings)

    skipped.extend(detect_all_ytd_only_periods(facts_by_metric))

    return results, skipped, warnings
