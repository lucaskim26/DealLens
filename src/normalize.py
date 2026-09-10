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

5. Fiscal year labeling does NOT assume a calendar fiscal year. An earlier
   version derived `fiscal_year` as `end.year` -- correct for a filer whose
   fiscal year happens to end December 31 (true of every company tested
   before Milestone 06), but wrong in general: Apple's fiscal 2024 ended
   September 28, 2024, and is labeled "2024" by Apple itself, which this
   milestone's multi-company validation exists specifically to catch rather
   than assume away.

   The fix reads the label from SEC's own `fy` field instead of computing
   it -- but not blindly, and this took two attempts to get right against
   MELI's own data before it actually generalized.

   Attempt 1: read `fy` off the EARLIEST-filed occurrence of a period
   (reasoning: `fy` means "fiscal year of the FILING," not "of the fact's
   own period" -- documented where `filing_fiscal_year` is defined in
   models.py -- but that problem shouldn't apply to a fact's original,
   first-ever-reported occurrence, since the filing that first reports a
   period would seem to necessarily *be* the filing for that period).
   Wrong: for periods from before MELI's own XBRL mandate (pre-2011ish),
   the EARLIEST XBRL-tagged occurrence of e.g. FY2008 wasn't MELI's
   original FY2008 10-K -- XBRL didn't exist for MELI yet in 2009 -- it
   was a much later filing's historical comparative table (a "5-year
   selected financial data" exhibit), tagged only once XBRL became
   mandatory. That later filing's `fy` describes ITS OWN fiscal year, not
   2008, so "earliest filed" silently produced fiscal_year=2010 for a
   period ending in 2008.

   Attempt 2: keep "earliest filed," but only trust its `fy` if it's
   structurally plausible for the fact's own `end` date -- a 12-month
   fiscal period spans parts of at most two calendar years, so a genuine
   label must satisfy `abs(fy - end.year) <= 1`. Better, but still wrong
   in a quieter way: some of those historical-comparative-table fy values
   happened to land only ONE year off the fact's true period (e.g. a fact
   ending 2009-12-31 first tagged in a filing whose own fiscal year was
   2010) -- close enough to slip past the plausibility bound while still
   being wrong.

   The actual fix: the real signal isn't how early an occurrence was
   filed, it's whether it was filed PROMPTLY after the period it covers --
   SEC requires a 10-K within 60-90 days of fiscal year end and a 10-Q
   within 40-45 days, with a further 15-/5-day extension available under
   Rule 12b-25, so 105 days is the legal maximum for any compliant primary
   filing (see _MAX_PROMPT_FILING_DAYS). That bound isn't just theoretically
   motivated: a wider, rounder 150-day window was tried first and let
   through a same-year-adjacent false positive -- a discrete Q4 figure
   (which a calendar-FY filer's own 10-K never tags, since the 10-K
   reports the full year, not the standalone quarter) whose only tagged
   occurrence is the FOLLOWING year's Q1 10-Q reporting it as a sequential
   comparative, landing ~120-135 days after Q4's own end -- inside 150,
   outside the legally-grounded 105. So: among occurrences filed within
   105 days after `end`, take the earliest, and use its `fy` -- still
   subject to the +-1-year plausibility bound as a second, independent
   check. If no occurrence was filed promptly (a period that was only ever
   tagged as historical comparative data, never as its own filing's
   primary period), or the resulting `fy` still fails plausibility, or
   `fy` is missing, fall back to the calendar year of `end` -- correct
   only for calendar-fiscal-year filers -- and count it; that count is
   surfaced in the run report (`fiscal_year_fallback_count`) rather than
   silently swallowed, so a fiscal-year label that used the weaker
   fallback is always visible, per the same "never silently assume"
   principle as rule 2's period classification. This generalizes to any
   fiscal year end, needs no per-company configuration, and reduces to the
   old calendar-year answer for every calendar-fiscal-year filer already
   tested.

   Robustness phase, step 1: the same prompt-occurrence's `fp` field gives
   a `fiscal_period` label ("FY"/"Q1"-"Q4") with exactly the same
   trustworthiness argument as `fy` -- it comes from the identical
   occurrence, so there's no new heuristic to justify. This mattered
   beyond just labeling: `calculations.py`'s YoY matching used to key on
   `end`'s exact (month, day), which silently never matches for any filer
   whose period-end dates shift year to year (a 52/53-week fiscal
   calendar -- Apple, and many other large filers). `fiscal_period` +
   `fiscal_year` replaces that with a date-free match on the filer's own
   labels. When no occurrence is prompt (the same case that falls back
   `fiscal_year` to calendar-year), `fiscal_period` is `None` rather than
   guessed -- there is no safe calendar-based fallback for "which quarter"
   the way there is for "which year," so a fact with an unreliable label
   is excluded from YoY matching outright, with a stated reason, rather
   than silently mismatched or estimated.

   The promptness check above needs to see EVERY tagged occurrence of a
   period, but `extract_metric`'s concept fallback (rule elsewhere in this
   module) only keeps occurrences under whichever single concept won that
   period -- lower-priority concepts' occurrences of the same period are
   discarded once a higher-priority concept claims it. That's the right
   behavior for choosing a VALUE (prefer the filer's current tag), but it
   silently hid the truly prompt occurrence when a filer migrated XBRL
   tags over time: MELI reported Q1 2016 revenue promptly under
   `SalesRevenueServicesNet` (filed 36 days after period end, fp="Q1"),
   then years later re-reported that same period as comparative data
   under `Revenues` after adopting ASC 606 tags (filed >2 years later,
   fp="FY" from the containing 10-K). `Revenues` outranks
   `SalesRevenueServicesNet` in the concept fallback list, so it claimed
   the period and the prompt occurrence never reached this function --
   directly caused fiscal_period to fall back to None for roughly a
   third of MELI's revenue history. Fixed by having `extract_metric`
   accumulate occurrences per period key across ALL candidate concepts
   (not just the winning one) for this function's purposes, while still
   using only the winning concept's occurrences to select the reported
   value.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from .concept_map import METRIC_SPECS, MetricSpec
from .derive import derive_quarterly_facts
from .share_integrity import apply_confirmed_unit_corrections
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


# SEC's filing deadlines run up to 90 days after period end for a 10-K
# (smallest filer category) and 45 for a 10-Q, and Rule 12b-25 allows a
# further 15-day (10-K) / 5-day (10-Q) extension on request -- so 105 days
# is the legal maximum for any compliant primary filing, derived from SEC's
# own deadline rules rather than picked by feel. It also turned out to
# matter empirically, not just in theory: a wider 150-day window let
# through a same-year-adjacent false positive -- a discrete Q4 figure (which
# MELI, like most calendar-FY filers, never tags in its own timely filing;
# a 10-K covering Q4 reports the full year, not the discrete quarter) whose
# only tagged occurrence is the FOLLOWING year's Q1 10-Q reporting it as a
# sequential comparative. That lands ~120-135 days after Q4's own end (Q1's
# own ~90-day end, plus Q1's own ~40-day filing deadline) -- outside 105,
# inside 150. 105 sits in the gap between "legally-latest compliant primary
# filing" and that comparative pattern, confirmed against real MELI data
# (see tests/test_normalize.py).
_MAX_PROMPT_FILING_DAYS = 105

# A 12-month fiscal period can span parts of at most two calendar years,
# so any legitimate fiscal-year label can only be the earlier or later of
# those two -- this is a structural bound, not a chosen tolerance. Kept as
# a second, independent check even after the promptness filter below.
_MAX_PLAUSIBLE_FY_OFFSET = 1


# What `fp` values are structurally consistent with a fact's own
# elapsed-duration-derived period_type. Guards against a second, subtler
# way `fp` can be unreliable even on a prompt, original occurrence: `fp`
# describes the FILING's own designated period, not necessarily the
# individual fact's -- a 10-K's own fp is always "FY", so a discrete Q4
# figure embedded in that 10-K's "quarterly financial data" supplementary
# table also gets tagged fp="FY", even though the fact itself is a 90-day
# duration. Found by direct comparison against the pre-fix MELI baseline
# (see tests/test_normalize.py); fy is unaffected -- 2023 is genuinely
# correct for a Q4 2023 fact filed in the FY2023 10-K, only fp is wrong.
_EXPECTED_FISCAL_PERIODS: dict[str, frozenset[str]] = {
    "FY": frozenset({"FY"}),
    "instant-FY": frozenset({"FY"}),
    "Q": frozenset({"Q1", "Q2", "Q3", "Q4"}),
    "instant-Q": frozenset({"Q1", "Q2", "Q3", "Q4"}),
    "YTD-H1": frozenset({"Q2"}),
    "YTD-9M": frozenset({"Q3"}),
}


def _derive_fiscal_labels(raw_group: list[dict], chosen: dict, period_type: str) -> tuple[int, str | None, bool]:
    """Fiscal year AND fiscal period labels per rule 5 in the module
    docstring. Both start from the same occurrence, so there's a single
    trust decision for *which occurrence*, not two independent ones -- but
    `fp` gets a second, independent consistency check (see
    _EXPECTED_FISCAL_PERIODS) that `fy` doesn't need.

    Prefers the `fy`/`fp` fields of whichever occurrence was filed
    PROMPTLY after this fact's own `end` date (see _MAX_PROMPT_FILING_DAYS)
    -- i.e. an occurrence that plausibly *is* the filing primarily
    reporting this period, not a later filing repeating it as historical
    comparative data. "Earliest filed" alone isn't a reliable proxy for
    that: a period from before a filer's XBRL mandate can have its
    EARLIEST-ever-tagged occurrence be a much later filing's comparative
    table, and that filing's `fy`/`fp` describe its own fiscal period, not
    this fact's. Filing promptness (was this filed within a normal SEC
    deadline window of the period it covers) is what actually
    distinguishes "this filing's own period" from "a comparative
    footnote" -- an earlier version of this function used only a +-1-year
    plausibility check on `fy`, which missed cases where a comparative
    table's filing year happened to land exactly one year after the
    fact's true period (see test coverage in tests/test_normalize.py for
    the real case this caught against MELI).

    Even a prompt, original occurrence's `fp` can still be wrong, though,
    in a different way `fy` isn't: `fp` is the FILING's own designated
    period, and a filing can embed facts for periods other than its own
    (a 10-K's own fp is "FY," but it can still tag a discrete Q4 figure in
    a supplementary table -- fp="FY" on a 90-day-duration fact). So `fp`
    is only accepted if it's structurally consistent with `period_type`
    (already independently derived from the fact's own elapsed days,
    before this function is called) -- e.g. only "Q1"-"Q4" is accepted
    for a `period_type` of "Q". An inconsistent `fp` is treated the same
    as a missing one: dropped to None, not guessed at or coerced.

    Returns (fiscal_year, fiscal_period, used_fallback). used_fallback is
    True whenever no occurrence was filed promptly, or the resulting `fy`
    still fails the +-1-year plausibility check, or `fy` is missing -- in
    which case fiscal_year falls back to the calendar year of `chosen`'s
    `end` (correct only for a calendar-fiscal-year filer, and the caller
    is expected to count it) and fiscal_period is None. There is no safe
    calendar-based fallback for "which quarter" the way there is for
    "which year," so a fact with used_fallback=True always has
    fiscal_period=None -- never a guess. Note `fiscal_period` can also be
    None with used_fallback=False: `fy` was trustworthy but `fp` failed
    its own consistency check.
    """
    end_date = date.fromisoformat(chosen["end"])
    end_year = end_date.year

    prompt_occurrences = [
        f for f in raw_group
        if 0 <= (date.fromisoformat(f["filed"]) - end_date).days <= _MAX_PROMPT_FILING_DAYS
    ]
    if prompt_occurrences:
        original = min(prompt_occurrences, key=lambda f: (f["filed"], f["accn"]))
        fy = original.get("fy")
        if fy is not None and abs(fy - end_year) <= _MAX_PLAUSIBLE_FY_OFFSET:
            fp = original.get("fp")
            if fp not in _EXPECTED_FISCAL_PERIODS.get(period_type, frozenset()):
                fp = None
            return fy, fp, False

    return end_year, None, True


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
    unclassified_count, fiscal_year_fallback_count).
    """
    us_gaap = company_facts.get("facts", {}).get("us-gaap", {})

    # period_key -> (concept_that_claimed_it, [raw facts for that period])
    period_to_group: dict[tuple, tuple[str, list[dict]]] = {}
    # period_key -> [raw facts for that period across EVERY candidate concept]
    # (not just the concept that ultimately claimed the value). A filer that
    # migrates XBRL tags over time (e.g. MELI: SalesRevenueServicesNet ->
    # Revenues) can have its true prompt/original occurrence of a period
    # tagged under an OLD concept, while a HIGHER-priority concept only
    # re-reports that same period much later as comparative data. Value
    # selection must still prefer the higher-priority concept (unchanged
    # below), but fiscal-label derivation needs to see occurrences from every
    # concept variant to find the genuinely prompt filing.
    period_to_all_occurrences: dict[tuple, list[dict]] = {}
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
            period_to_all_occurrences.setdefault(key, []).append(rf)
            existing = period_to_group.get(key)
            if existing is not None and existing[0] != concept:
                continue  # already claimed by a higher-priority concept
            group = period_to_group.setdefault(key, (concept, []))
            group[1].append(rf)

    normalized: list[NormalizedFact] = []
    duplicates_resolved = 0
    unclassified_count = 0
    fiscal_year_fallback_count = 0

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

        fiscal_year, fiscal_period, used_fallback = _derive_fiscal_labels(
            period_to_all_occurrences[key], chosen, period_type
        )
        if used_fallback:
            fiscal_year_fallback_count += 1

        normalized.append(
            NormalizedFact(
                metric=spec.key,
                label=spec.label,
                statement=spec.statement,
                concept=concept,
                unit=spec.unit,
                period_type=period_type,
                fiscal_year=fiscal_year,
                fiscal_period=fiscal_period,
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
    return (
        normalized,
        concepts_available,
        concepts_used,
        duplicates_resolved,
        unclassified_count,
        fiscal_year_fallback_count,
    )


def suppress_ambiguous_fiscal_periods(
    facts: list[NormalizedFact],
) -> tuple[list[NormalizedFact], int]:
    """Drop `fiscal_period` to None where two different periods claim it.

    A fiscal year has exactly one Q1, one Q2, one Q3 and one Q4. When two
    distinct periods inside one (fiscal_year, period_type) carry the SAME
    fiscal_period label, at least one of them is wrong.

    That happens because SEC's own `fp` field is sometimes wrong, and rule 5
    above has no way to see it. `_derive_fiscal_labels` takes `fp` from a
    promptly-filed occurrence and checks it against _EXPECTED_FISCAL_PERIODS,
    but that check validates SHAPE, not IDENTITY -- any of "Q1".."Q4" is
    structurally legal for a 90-day period, so a genuinely misfiled label
    passes. Two real examples out of the 16 covered companies:

        T     2021-07-01..2021-09-30  10-Q filed 2021-11-04  fp=Q2  (is Q3)
        NVDA  2010-05-03..2010-08-01  10-Q filed 2010-08-30  fp=Q3  (is Q2)

    NVDA's are systematically off by one across that era. Left alone, the
    duplicate silently displaced a correct fact in calculations.py's YoY
    index and produced growth figures measured against the wrong quarter.

    Nothing here decides WHICH label is wrong. The evidence does not say,
    and inferring it from period ordering would be exactly the confident
    guess this module refuses to make elsewhere (see the docstring of
    `_derive_fiscal_labels` on why there is no calendar fallback for "which
    quarter"). So the whole ambiguous group drops to fiscal_period=None --
    the same state normalize.py already uses for a label it cannot trust.

    Values, periods, fiscal_year and period_type are untouched: only the
    label is suppressed. No fact is dropped. Downstream, a fact with
    fiscal_period=None is already excluded from anything that needs to know
    which quarter it is (YoY matching, derive.py's guard 3) rather than
    matched on a guess.

    Returns (facts, count_suppressed).
    """
    groups: dict[tuple, list[NormalizedFact]] = {}
    for fact in facts:
        if fact.fiscal_period is None:
            continue
        groups.setdefault((fact.fiscal_year, fact.period_type, fact.fiscal_period), []).append(fact)

    ambiguous: set[tuple] = set()
    for group in groups.values():
        # Identity is the period itself, not the end date alone: two facts
        # sharing an end but differing in start are still distinct periods.
        if len({(f.start, f.end) for f in group}) > 1:
            ambiguous.update((f.period_type, f.start, f.end) for f in group)

    if not ambiguous:
        return facts, 0
    return (
        [
            replace(f, fiscal_period=None)
            if (f.period_type, f.start, f.end) in ambiguous
            else f
            for f in facts
        ],
        len(ambiguous),
    )


def normalize_all(
    company_facts: dict, derive: bool = True
) -> tuple[dict[str, list[NormalizedFact]], dict]:
    """Normalize every metric in METRIC_SPECS. Returns (facts_by_metric, report).

    Milestone 15.7: with `derive=True` (the default), discrete quarters the
    filer never tagged are reconstructed by subtraction from its own
    year-to-date disclosures -- see src/derive.py for the method and its
    guards. Derived facts carry a `derivation`; reported facts never do.

    Derivation happens HERE, inside normalization, rather than in each
    script that consumes normalized data. Every consumer -- calculations,
    valuation, context, diff, sync_data -- then sees exactly the same fact
    set by construction, which is the only way to guarantee that a quarter
    exists for the trend engine and the frontend alike. A second caller
    that forgot to derive would produce a company page that silently
    disagrees with itself.

    `derive=False` exists to prove the milestone's governing principle
    ("M15.7 adds facts; it changes no rule, threshold, weight,
    classification function, or wording"): regenerating with it off must
    reproduce the pre-M15.7 artifacts exactly.
    """
    facts_by_metric: dict[str, list[NormalizedFact]] = {}
    report: dict = {"entity": company_facts.get("entityName"), "cik": company_facts.get("cik"), "metrics": {}}

    for spec in METRIC_SPECS:
        facts, concepts_available, concepts_used, dup_count, unclassified, fy_fallback = extract_metric(
            company_facts, spec
        )
        facts_by_metric[spec.key] = facts
        report["metrics"][spec.key] = {
            "label": spec.label,
            "statement": spec.statement,
            "concepts_available": concepts_available,
            "concepts_used": concepts_used,
            "duplicates_resolved": dup_count,
            "unclassified_periods_dropped": unclassified,
            "fiscal_year_fallback_count": fy_fallback,
        }

    # Before ANY consumer sees these facts, and before derivation, which
    # must not build on a label that is known to be untrustworthy.
    ambiguous_labels = 0
    for spec in METRIC_SPECS:
        facts_by_metric[spec.key], suppressed = suppress_ambiguous_fiscal_periods(
            facts_by_metric[spec.key]
        )
        report["metrics"][spec.key]["ambiguous_fiscal_period_labels"] = suppressed
        ambiguous_labels += suppressed
    report["ambiguous_fiscal_period_labels"] = ambiguous_labels

    # Milestone 15.9. Before derivation and before any consumer: where two
    # readings of one period differ by a power of ten and diluted EPS does
    # not move inversely, the difference is a unit-scale tagging error, not
    # a split. Selecting the correct-scale reading is a choice between two
    # recorded observations, and the rejected one is preserved on the fact.
    facts_by_metric, scale_stats = apply_confirmed_unit_corrections(facts_by_metric)
    report["scale_corrections"] = scale_stats

    derivation_stats: dict | None = None
    if derive:
        facts_by_metric, derivation_stats = derive_quarterly_facts(facts_by_metric)

    # Period counts are taken AFTER derivation so the report describes the
    # fact set consumers actually receive, with `derived_periods` naming how
    # many of those quarters were reconstructed rather than filed.
    for spec in METRIC_SPECS:
        facts = facts_by_metric[spec.key]
        report["metrics"][spec.key].update(
            {
                "found": len(facts) > 0,
                "periods_found": len(facts),
                "fy_periods": sum(1 for f in facts if f.period_type in ("FY", "instant-FY")),
                "q_periods": sum(1 for f in facts if f.period_type in ("Q", "instant-Q")),
                "ytd_periods": sum(1 for f in facts if f.period_type.startswith("YTD")),
                "derived_periods": sum(1 for f in facts if f.derivation is not None),
                "precision_change_periods": sum(1 for f in facts if f.revision_type == "precision_change"),
                "material_restatement_periods": sum(1 for f in facts if f.revision_type == "material_restatement"),
            }
        )

    if derivation_stats is not None:
        report["derivation"] = derivation_stats

    return facts_by_metric, report
