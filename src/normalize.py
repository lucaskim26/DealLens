"""Turn raw SEC company-facts JSON into NormalizedFact records.

Four rules are implemented here, each documented where it's applied:

1. Concept fallback: for each metric, candidate XBRL concepts are tried in
   priority order (src/concept_map.py). The first candidate that reports a
   given period "claims" it; a lower-priority candidate is only used for
   periods the higher-priority one doesn't cover.

2. Annual / quarterly / YTD classification (duration facts only): SEC
   duration facts carry a start and end date but no explicit "is this a
   discrete quarter or a cumulative year-to-date figure" flag. We derive it
   from the elapsed days between start and end:
     - ~365 days  -> "FY"      (full fiscal year)
     - ~90 days   -> "Q"       (discrete quarter)
     - ~181 days  -> "YTD-H1"  (six-month cumulative, e.g. Q2 10-Q)
     - ~273 days  -> "YTD-9M"  (nine-month cumulative, e.g. Q3 10-Q)
   YTD periods are kept in their own bucket and are never treated as, or
   merged into, a discrete quarter. Anything outside these windows is
   dropped rather than guessed at (recorded as "unclassified" in the run
   report). Balance-sheet facts are instantaneous (a single `end` date), so
   this ambiguity doesn't apply to them; they're classified only by which
   filing type (10-K vs 10-Q) reported them.

3. Provenance vs. restatement: SEC often reports the same (concept, period)
   fact more than once -- most commonly because GAAP comparative statements
   require repeating a prior period's figure in later filings (e.g. a fiscal
   year-end balance sheet date is repeated as the "prior period" comparative
   column in every 10-Q filed during the following year). That repetition is
   NOT a restatement, and treating "most recently filed" as automatically
   authoritative -- as an earlier version of this code did -- means a normal
   comparative re-report can silently steal a fact's provenance away from
   the filing that actually reported it first, even though the number never
   changed. So: group facts by (concept, start, end), in filed-date order,
   and compare the EARLIEST (original) occurrence against the LATEST:

     - `revision_type = "none"`: identical value. Keep the earliest filing's
       provenance -- the common case.
     - `revision_type = "precision_change"`: the value differs, but a later
       filing simply reports the same figure at a coarser rounding unit --
       e.g. an exact dollar amount later rounded to the nearest thousand.
       This is detected from the reported numbers themselves, not from
       SEC metadata: SEC's companyfacts API does not expose the XBRL
       `decimals` attribute that would state a fact's precision directly
       (checked: no `decimals`/`precision` field exists anywhere in this
       API's response). So precision is *inferred* from trailing zeros in
       `val` (see `_implied_precision`). A difference is classified as a
       precision change only if BOTH hold:
         (a) `_implied_precision(later) > _implied_precision(original)`
             -- the later filing is genuinely coarser, and
         (b) `abs(original - later) < _implied_precision(later)`
             -- the gap is smaller than one unit of that coarser precision,
             i.e. fully explained by rounding/truncation error. (Strict
             "<", not "<=": a gap of exactly one full unit is not provably
             rounding noise.)
       This is a hard, auditable boundary derived from the data's own
       precision, not a chosen percentage tolerance -- deliberately, so it
       never suppresses a real difference just for being numerically small
       (e.g. two facts differing by exactly $1 at unchanged precision are
       still `material_restatement`, not swept under "close enough").
     - `revision_type = "material_restatement"`: the value differs and the
       precision test above doesn't explain it (precision didn't widen, or
       the gap exceeds the coarser unit, or the unit isn't USD, or either
       value isn't a whole number). The latest value is selected.

   Whenever `revision_type != "none"`, the original filing's value and
   provenance are preserved on the record (`original_value`, `original_form`,
   `original_filed`, `original_accession_number`) rather than discarded --
   including for `precision_change`, so the exact originally-filed figure
   is never lost even when it's judged immaterial.

   Only the earliest and latest occurrences are compared; an intermediate
   occurrence that briefly differed and was then corrected back to the
   original value would not be flagged. Given the small number of periods
   involved here, this is inspectable by hand if it ever matters.

4. Source form filtering: only facts reported on 10-K, 10-K/A, 10-Q, or
   10-Q/A are considered. SEC's companyfacts API also returns XBRL facts
   tagged in other filing types -- e.g. a DEF 14A (proxy) commonly re-tags
   `NetIncomeLoss` for its pay-versus-performance table, using the same
   period dates as the 10-K. Those aren't the financial statements, and
   without this filter a later-filed proxy fact could be mistaken for a
   restatement (or silently steal provenance) under rule 3 above.
"""

from __future__ import annotations

from datetime import date

from .concept_map import METRIC_SPECS, MetricSpec
from .models import NormalizedFact

_PRIMARY_STATEMENT_FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A"}

# Tolerance windows (in days) for classifying a duration fact.
_FY_DAYS = (340, 386)
_Q_DAYS = (75, 100)
_YTD_H1_DAYS = (160, 200)
_YTD_9M_DAYS = (250, 290)


def classify_duration_days(days: int) -> str | None:
    if _FY_DAYS[0] <= days <= _FY_DAYS[1]:
        return "FY"
    if _Q_DAYS[0] <= days <= _Q_DAYS[1]:
        return "Q"
    if _YTD_H1_DAYS[0] <= days <= _YTD_H1_DAYS[1]:
        return "YTD-H1"
    if _YTD_9M_DAYS[0] <= days <= _YTD_9M_DAYS[1]:
        return "YTD-9M"
    return None


def _period_key(raw_fact: dict, period_type: str) -> tuple:
    if period_type == "instant":
        return (raw_fact["end"],)
    return (raw_fact.get("start"), raw_fact["end"])


def _implied_precision(val: float) -> int | None:
    """Infer a value's rounding unit from its own trailing zeros.

    Returns 10**(count of trailing zeros), e.g. 966848000 -> 1000. Returns
    None for non-whole numbers (e.g. EPS) or zero, where this inference
    isn't meaningful.
    """
    if val != int(val):
        return None
    v = abs(int(val))
    if v == 0:
        return None
    precision = 1
    while v % (precision * 10) == 0:
        precision *= 10
    return precision


def _classify_revision(original_val: float, later_val: float, unit: str) -> str:
    """Classify a value difference per rule 3 in the module docstring.

    Returns "none" | "precision_change" | "material_restatement".
    """
    if original_val == later_val:
        return "none"
    if unit != "USD":
        # No comparable magnitude-based rounding convention for per-share
        # or other non-USD units; any difference is treated as material.
        return "material_restatement"

    precision_original = _implied_precision(original_val)
    precision_later = _implied_precision(later_val)
    if precision_original is None or precision_later is None:
        return "material_restatement"

    widened = precision_later > precision_original
    within_rounding_error = abs(original_val - later_val) < precision_later
    if widened and within_rounding_error:
        return "precision_change"
    return "material_restatement"


def _resolve_duplicates(raw_facts: list[dict], unit: str) -> tuple[dict, dict | None, str, int]:
    """Apply the provenance-vs-restatement rule (see module docstring, rule 3).

    Returns (chosen_fact, original_fact_or_None, revision_type, duplicates_dropped).
    `original_fact` is None only when revision_type is "none".
    """
    ordered = sorted(raw_facts, key=lambda f: (f["filed"], f["accn"]))
    original = ordered[0]
    latest = ordered[-1]

    revision_type = _classify_revision(original["val"], latest["val"], unit)
    if revision_type == "none":
        return original, None, "none", len(raw_facts) - 1
    return latest, original, revision_type, len(raw_facts) - 1


def extract_metric(company_facts: dict, spec: MetricSpec):
    """Extract all periods for one metric.

    Returns (facts, concepts_available, concepts_used, duplicates_resolved,
    unclassified_count).
    """
    us_gaap = company_facts.get("facts", {}).get("us-gaap", {})

    # period_key -> (concept_that_claimed_it, [raw facts for that period])
    period_to_group: dict[tuple, tuple[str, list[dict]]] = {}
    concepts_available: list[str] = []

    for concept in spec.concepts:  # priority order = fallback order
        concept_data = us_gaap.get(concept)
        if not concept_data:
            continue
        raw_facts = concept_data.get("units", {}).get(spec.unit)
        if not raw_facts:
            continue
        concepts_available.append(concept)

        for rf in raw_facts:
            if rf.get("form") not in _PRIMARY_STATEMENT_FORMS:
                continue  # not a primary financial-statement filing
            if spec.period_type == "duration" and "start" not in rf:
                continue  # malformed for a duration concept; skip defensively
            key = _period_key(rf, spec.period_type)
            existing = period_to_group.get(key)
            if existing is not None and existing[0] != concept:
                continue  # already claimed by a higher-priority concept
            group = period_to_group.setdefault(key, (concept, []))
            group[1].append(rf)

    normalized: list[NormalizedFact] = []
    duplicates_resolved = 0
    unclassified_count = 0

    for key, (concept, raw_group) in period_to_group.items():
        chosen, original, revision_type, dropped = _resolve_duplicates(raw_group, spec.unit)
        duplicates_resolved += dropped
        has_original = original is not None

        if spec.period_type == "instant":
            # A balance-sheet date's nature (fiscal-year-end vs quarter-end)
            # is intrinsic to the date itself, not to which filing happens to
            # report it. The same December 31 fiscal-year-end balance is
            # re-reported as a comparative column in later 10-Qs (e.g. a Q2
            # 10-Q's balance sheet shows both the current quarter-end and the
            # prior fiscal year-end for comparison) -- classifying by the
            # *winning* fact's form alone would mislabel that date "quarterly"
            # once a later 10-Q happens to win the restatement dedupe above.
            # So: if this date was EVER reported via a 10-K, it's a
            # fiscal-year-end, regardless of which filing's value was chosen.
            if any(f["form"].startswith("10-K") for f in raw_group):
                period_type = "instant-FY"
            elif chosen["form"].startswith("10-Q"):
                period_type = "instant-Q"
            else:
                period_type = "instant-OTHER"
            start = None
        else:
            start_date = date.fromisoformat(chosen["start"])
            end_date = date.fromisoformat(chosen["end"])
            days = (end_date - start_date).days
            period_type = classify_duration_days(days)
            if period_type is None:
                unclassified_count += 1
                continue
            start = chosen["start"]

        normalized.append(
            NormalizedFact(
                metric=spec.key,
                label=spec.label,
                statement=spec.statement,
                concept=concept,
                unit=spec.unit,
                period_type=period_type,
                fiscal_year=date.fromisoformat(chosen["end"]).year,
                start=start,
                end=chosen["end"],
                value=chosen["val"],
                form=chosen["form"],
                filed=chosen["filed"],
                accession_number=chosen["accn"],
                filing_fiscal_year=chosen.get("fy"),
                filing_fiscal_period=chosen.get("fp"),
                revision_type=revision_type,
                original_value=original["val"] if has_original else None,
                original_form=original["form"] if has_original else None,
                original_filed=original["filed"] if has_original else None,
                original_accession_number=original["accn"] if has_original else None,
            )
        )

    normalized.sort(key=lambda f: (f.end, f.period_type))
    concepts_used = sorted({f.concept for f in normalized})
    return normalized, concepts_available, concepts_used, duplicates_resolved, unclassified_count


def normalize_all(company_facts: dict) -> tuple[dict[str, list[NormalizedFact]], dict]:
    """Normalize every metric in METRIC_SPECS. Returns (facts_by_metric, report)."""
    facts_by_metric: dict[str, list[NormalizedFact]] = {}
    report: dict = {"entity": company_facts.get("entityName"), "cik": company_facts.get("cik"), "metrics": {}}

    for spec in METRIC_SPECS:
        facts, concepts_available, concepts_used, dup_count, unclassified = extract_metric(company_facts, spec)
        facts_by_metric[spec.key] = facts
        report["metrics"][spec.key] = {
            "label": spec.label,
            "statement": spec.statement,
            "found": len(facts) > 0,
            "periods_found": len(facts),
            "fy_periods": sum(1 for f in facts if f.period_type in ("FY", "instant-FY")),
            "q_periods": sum(1 for f in facts if f.period_type in ("Q", "instant-Q")),
            "ytd_periods": sum(1 for f in facts if f.period_type.startswith("YTD")),
            "concepts_available": concepts_available,
            "concepts_used": concepts_used,
            "duplicates_resolved": dup_count,
            "unclassified_periods_dropped": unclassified,
            "precision_change_periods": sum(1 for f in facts if f.revision_type == "precision_change"),
            "material_restatement_periods": sum(1 for f in facts if f.revision_type == "material_restatement"),
        }

    return facts_by_metric, report
