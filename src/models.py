"""Normalized fact representation.

This is the shape the future DealLens application is meant to consume:
one record per (metric, period), with enough provenance to trace any
number back to the exact SEC filing and XBRL tag it came from.

Note on `filing_fiscal_year` / `filing_fiscal_period`: SEC's `fy`/`fp`
fields describe the fiscal year/period of the FILING that reported a fact,
not of the fact's own period. A 2023 figure re-reported as a comparative in
a 2025-filed 10-K carries fy=2025 in SEC's data. `NormalizedFact.fiscal_year`
and `fiscal_period` sidestep this: both are read from the ORIGINAL
(promptly-filed) occurrence's own `fy`/`fp`, which is not subject to the
comparative-re-report problem (see normalize.py rule 5) -- not from a
calendar-date calculation, so they're correct for non-calendar fiscal years
and shifting fiscal period-end dates too (Milestone 06 generalization work).
Use `fiscal_year`, `fiscal_period`, `period_type`, `start`, and `end` to
identify what period a record covers; treat the filing_* fields as
raw-provenance-only, since they reflect the filing that supplied the
*value*, which can differ from the filing that establishes the fiscal
labels. `fiscal_period` is `None` when no occurrence could be trusted
(same "never silently assume" fallback as `fiscal_year`, but there's no
safe calendar-based fallback for *which quarter* the way there is for
*which year* -- a fact with `fiscal_period is None` is correctly excluded
from anything that needs to match "the same fiscal quarter a year apart"
rather than matched on a guess (see calculations.py's YoY matching).

Note on `revision_type` / `original_*`: see the provenance-vs-restatement
rule documented at the top of normalize.py. `form`/`filed`/`accession_number`
always describe the filing the *selected value* came from -- the original
filing when the value was never revised, or the later, correcting filing
when it was. `revision_type` is one of three states:
  - "none": every occurrence of this period reported the same value.
  - "precision_change": the value differs, but only because a later filing
    reports it at a coarser rounding precision (e.g. exact dollars vs.
    nearest thousand) -- the underlying reported amount is unchanged.
  - "material_restatement": the value differs and precision alone doesn't
    explain it -- a genuine revision.
Whenever `revision_type != "none"`, `original_value`/`original_form`/
`original_filed`/`original_accession_number` preserve what the original
filing reported, so nothing is silently discarded, even for precision
changes.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class DerivationOperand:
    """One reported fact consumed by a derivation, recorded alongside the
    derived value so the arithmetic can be re-stated to a reader without a
    second lookup, and traced to its filing via `accession_number`."""

    role: str  # "minuend" | "subtrahend"
    period_type: str  # "YTD-H1" | "YTD-9M" | "FY" | "Q"
    fiscal_period: str | None
    end: str
    value: float
    accession_number: str
    # The operand's own revision state. A derived fact's `revision_type` is
    # always "none" -- it was never filed, so it was never revised -- which
    # would otherwise erase the fact that a *precision_change* operand fed
    # it. derive.py blocks material_restatement operands but permits
    # precision changes; this is where that residual risk stays visible.
    revision_type: str


@dataclass(frozen=True)
class Derivation:
    """Milestone 15.7: why a NormalizedFact exists even though the filer
    never tagged that period directly.

    Most filers report a discrete quarter only for Q1 -- Q2/Q3 arrive as
    year-to-date cumulatives and Q4 only inside the annual figure. That
    left every company's quarterly cash-flow history as a series of
    year-apart Q1s. A discrete quarter is recoverable by subtraction
    (Q2 = H1 - Q1), but a derived number must never be mistaken for one
    the company filed, so `NormalizedFact.derivation` is None for every
    reported fact and set only here.

    `method` names an entry in src/derive.py's registry -- a derivation is
    legal only if its method is defined there, never ad hoc. `operands`
    keeps each source fact's own period, value and accession so the
    explanation ("Q2 = H1 $64,088M - Q1 $32,226M") is reconstructible from
    this object alone."""

    method: str  # "ytd_subtraction" -- the only method defined today
    operands: tuple[DerivationOperand, ...]


@dataclass(frozen=True)
class ScaleCorrection:
    """Milestone 15.9: why this fact's value is NOT the one normalize.py's
    duplicate resolution would otherwise have selected.

    Filers sometimes tag one period twice at different scales -- KO's Q1
    2017 diluted shares are 4,334,000,000 in the original 10-Q and 4,334 in
    a 2018 comparative, same concept, same `unit: "shares"`. The ordinary
    "a later filing corrects an earlier one" rule then picks whichever came
    last, which is right roughly half the time.

    A correction is recorded here only when the evidence decides it: two
    readings of one period, a power-of-ten apart, with diluted EPS NOT
    moving inversely between them (a stock split restates EPS by 1/k; a
    mis-scaled share tag does not touch EPS at all). Both observations are
    kept -- the rejected one is not deleted, only set aside, and this
    record says which rule set it aside and why."""

    rule: str  # "R1+R2" -- see src/share_integrity.py
    scale_factor: float  # 1e3 / 1e6 / 1e9
    selected_value: float
    selected_accession_number: str
    rejected_value: float
    rejected_accession_number: str
    evidence: str  # why the rejected observation was judged mis-scaled


@dataclass(frozen=True)
class BasisAdjustment:
    """Milestone 15.10: why a share count used for market capitalisation is
    not the number SEC reported.

    Alpha Vantage prices are as-traded -- AAPL closes at 645.57 on
    2014-06-06 and 91.28 a week later, across its 7:1 split. SEC share
    counts are restated: a 2013 quarter re-reported in a 2015 filing
    carries the post-split basis. Multiplying one by the other overstated
    AAPL's market cap sevenfold and published a Price-to-Book of 32 where
    its neighbours read 4.7.

    This record makes the transformation auditable rather than silent. The
    reported SEC value is preserved in `reported_value`; nothing on the
    NormalizedFact is mutated, and `comparable_value` exists only to be
    multiplied by a price of the same vintage.

    Eligibility is deliberately narrow (see src/basis.py): the ratio comes
    from SEC's own `StockholdersEquityNoteStockSplitConversionRatio1`, the
    effective date comes from an independently observed price
    discontinuity -- SEC's assertion is dated by the filing's period end,
    not the event -- and the fact's own period must NOT contain the event,
    because a weighted average spanning a split already incorporates it and
    dividing again would produce a tidy number with no meaning.

    Milestone 15.12.1 widened this from share counts to every per-share
    input (diluted EPS too), and moved the target basis from the period end
    to the date of the price the value is combined with. For a share COUNT
    the span refusal above still holds; for a per-share AMOUNT it does not,
    on filing evidence documented in src/basis.py."""

    action: str  # "stock_split" -- the only type this milestone handles
    event_date: str  # effective date, from the price series
    sec_ratio: float  # asserted by the filer
    price_ratio: float  # independently measured, corroborating
    sec_accession_numbers: tuple[str, ...]
    reported_value: float  # exactly what SEC reported
    adjustment_factor: float  # comparable_value = reported_value / adjustment_factor
    comparable_value: float  # on the basis of the price it is combined with
    # A share count spanning an event is never adjusted, so this is False for
    # shares. M15.12.1: a per-share AMOUNT (EPS) may be True -- see basis.py.
    period_spans_event: bool
    eligibility: str  # why this transformation was permitted
    # Milestone 15.12.1: the basis is converted FROM the filing that supplied
    # the value TO the date of the price it meets.
    basis_from: str | None = None
    basis_to: str | None = None


@dataclass(frozen=True)
class NormalizedFact:
    metric: str  # e.g. "revenue"
    label: str  # e.g. "Revenue"
    statement: str  # "income_statement" | "balance_sheet" | "cash_flow"
    concept: str  # actual XBRL concept used, e.g. "Revenues"
    unit: str  # "USD" | "USD/shares"
    period_type: str  # "FY" | "Q" | "YTD-H1" | "YTD-9M" | "instant-FY" | "instant-Q"
    fiscal_year: int  # filer's own fiscal-year label (see normalize.py rule 5); not calendar-year-of-`end`
    fiscal_period: str | None  # filer's own "FY"/"Q1"-"Q4" label; None if no occurrence could be trusted
    start: str | None  # ISO date, None for instant facts
    end: str  # ISO date
    value: float  # selected value: original, unless revision_type != "none"
    form: str  # filing that reported the selected value
    filed: str  # ISO date the selected filing was filed
    accession_number: str  # accession of the selected filing
    filing_fiscal_year: int | None  # SEC "fy": fiscal year of the FILING, not of this fact's period
    filing_fiscal_period: str | None  # SEC "fp": fiscal period of the FILING, not of this fact's period
    revision_type: str  # "none" | "precision_change" | "material_restatement"
    original_value: float | None  # set whenever revision_type != "none"; the first-filed value
    original_form: str | None
    original_filed: str | None
    original_accession_number: str | None

    # Milestone 15.7. None means "the filer reported this period directly"
    # -- the default, so a fact is only ever derived by explicit intent.
    # See Derivation, and src/derive.py for the guards that gate it.
    derivation: Derivation | None = None

    # Milestone 15.9. None means "no scale anomaly was found for this
    # period" -- the default, so a value is only ever re-selected by
    # explicit, evidenced intent. Deliberately NOT reusing `derivation`:
    # that field means "this quarter was reconstructed by subtraction" and
    # drives the frontend's "Trimestre derivado" marker, which would be a
    # false label here. See src/share_integrity.py.
    scale_correction: ScaleCorrection | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class CalculationInput:
    """One NormalizedFact consumed by a calculation, kept alongside the
    result so every derived number can be traced back to exactly what
    produced it -- same traceability principle as NormalizedFact itself."""

    metric: str  # e.g. "revenue"
    period_type: str
    fiscal_year: int
    end: str
    value: float
    revision_type: str  # carried through from the source NormalizedFact
    # Milestone 15.7. True when the source NormalizedFact was reconstructed
    # by subtraction rather than reported. Carried here so the reported vs.
    # derived distinction survives into every CalculatedMetric, instead of
    # dying at the normalize layer.
    derived: bool = False


@dataclass(frozen=True)
class CalculatedMetric:
    """A derived metric computed from one or more NormalizedFacts.

    One shape covers margins (2 inputs, same period), YoY growth (2 inputs,
    same period_type a year apart), and FCF (2 inputs, same period) alike --
    see src/calculations.py for how each is built.
    """

    metric: str  # "gross_margin" | "operating_margin" | "net_income_margin"
                 # | "revenue_yoy_growth" | "free_cash_flow"
    label: str
    period_type: str  # the period this result is FOR
    fiscal_year: int
    end: str
    value: float
    unit: str  # "ratio" | "USD"
    inputs: tuple[CalculationInput, ...]
    # Milestone 16.1. Named limitations of this figure's PROVENANCE, not of
    # its arithmetic: the number is what it says it is, and something about
    # where its inputs came from is worth disclosing at the point it is
    # read. See PROVENANCE_FLAGS for the vocabulary.
    #
    # Shared rather than valuation-only on purpose: one shape for every
    # calculated figure, and the vocabulary is expected to outgrow
    # valuation. The cost is an empty field on every margin and growth
    # record, which is the right trade for not maintaining two shapes.
    #
    # EMPTY MEANS NO FLAG WAS RAISED. It does NOT mean "verified clean", and
    # a record written before this field existed carries no information
    # either way -- a consumer must never infer a clean state from an
    # absent or legacy value.
    provenance_flags: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return asdict(self)  # asdict recurses into the inputs tuple too


# Milestone 16.1. The flag vocabulary, defined here beside the field rather
# than at the one call site that raises it, so a reader of the model can see
# what a flag can say.
#
# RESTATED_VALUE_PRE_RESTATEMENT_PRICE is the residual src/price_vintage.py
# records as deliberately unsolved -- the one failure mode in that module
# that does not fail safe:
#
#   A period is priced at the first close on or after its figures were
#   FIRST public (`original_filed`), which removes look-ahead on the price.
#   But the value used is the one the SELECTED filing reported, and when a
#   later filing materially restated the period, that restated number did
#   not exist on the price's date. The result is arithmetically valid and
#   economically inconsistent.
#
# Which of those restatements a confirmed corporate action explains is
# decided by `basis.classify_restatement`, and this flag is raised only for
# the ones it does NOT. Milestone 16.2 replaced the first attempt at that
# test -- see that function for why, and for the counts it produces.
#
# This flag DISCLOSES; it changes no number and no methodology. Whether
# these outputs should eventually be withdrawn, re-anchored or left as they
# are is a separate decision, to be taken with the counts in hand rather
# than before them.
RESTATED_VALUE_PRE_RESTATEMENT_PRICE = "restated_value_pre_restatement_price"

# Milestone 16.2. The same situation, except that the evidence does not
# settle whether a corporate action explains it -- a period restated from or
# to zero, where no ratio can be compared against an action's.
#
# A SEPARATE FLAG RATHER THAN SILENCE OR THE ONE ABOVE. "We cannot tell"
# differs from "nothing explains this", and collapsing the two would either
# overstate what is known or hide a limitation entirely. Measured over the
# current universe this raises nothing; it exists so that the uncomputable
# case has somewhere honest to go when it arrives.
RESTATEMENT_BASIS_UNDETERMINED = "restatement_basis_undetermined"

PROVENANCE_FLAGS: frozenset[str] = frozenset({
    RESTATED_VALUE_PRE_RESTATEMENT_PRICE,
    RESTATEMENT_BASIS_UNDETERMINED,
})


@dataclass(frozen=True)
class InsightEvidence:
    """One CalculatedMetric a rule examined, kept alongside the Insight it
    produced -- same traceability principle carried through a third layer.
    From here, the full chain (Insight -> CalculatedMetric.inputs ->
    NormalizedFact -> SEC filing) can be reconstructed by matching on
    (metric, period_type, end) against data/calculated/ and data/normalized/.
    """

    metric: str  # e.g. "revenue_yoy_growth"
    period_type: str
    fiscal_year: int
    end: str
    value: float
    # Milestone 15.7. True when ANY CalculationInput behind this metric was
    # derived -- a margin computed from a derived revenue is itself only as
    # reported as its least-reported input. The frontend (M15.8) marks
    # these; no rule in context.py reads it, by design.
    derived: bool = False


@dataclass(frozen=True)
class Insight:
    """A rule-based, deterministic observation about a company's trend,
    generated by src/context.py from calculated metrics -- no LLM involved.
    """

    topic: str  # "revenue_growth" | "margin_trend" | "cash_flow_health"
    metric: str  # underlying CalculatedMetric.metric this reads, e.g. "gross_margin"
    period_type: str  # period_type of the period this insight is FOR (FY or Q)
    fiscal_year: int
    end: str
    signal: str  # "positive" | "negative" | "neutral" | "warning"
    headline: str  # short human-readable summary
    detail: str  # longer explanation including the actual numbers
    evidence: tuple[InsightEvidence, ...]  # the trailing calculated metrics examined

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class ValuationInsight:
    """A rule-based observation about whether a valuation multiple is
    currently high, fair, or low relative to the company's OWN historical
    range -- Milestone 08.

    Deliberately NOT an Insight: valuation has no universal "good" level (a
    P/E of 30 is cheap for one company and expensive for another), so
    `level` describes where the multiple's own value sits relative to its
    own trailing history, not a judgment fed into DealLensTake.verdict_score.
    This is a structural guarantee, not just a convention -- a
    ValuationInsight cannot be passed to take.synthesize_take (which
    expects Insight objects; it's a type mismatch), so Valuation cannot
    silently leak into the Fundamentals score the way an untracked Insight
    topic could (see take.py's _DEFAULT_TOPIC_WEIGHT fallback).
    """

    topic: str  # "pe_valuation" | "pb_valuation" | "fcf_yield_valuation"
    metric: str  # underlying CalculatedMetric.metric, e.g. "pe_ratio"
    period_type: str  # "FY" | "Q"
    fiscal_year: int
    end: str
    level: str  # "high" | "fair" | "low" -- relative to the company's OWN history, not a universal benchmark
    headline: str
    detail: str
    evidence: tuple[InsightEvidence, ...]

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class TakeSignal:
    """One Insight folded into a DealLensTake -- just enough to render a
    bullet in the bull/bear/neutral lists, plus the weight it contributed
    to the verdict score."""

    topic: str
    headline: str
    signal: str  # "positive" | "negative" | "warning" | "neutral"
    weight: float


@dataclass(frozen=True)
class DealLensTake:
    """Deterministic synthesis of a period's Insights into a headline
    verdict -- no LLM, just a documented, auditable weighted average (see
    src/take.py). Produced separately for FY and Q; never pooled together.
    """

    period_type: str  # "FY" | "Q"
    fiscal_year: int
    end: str
    bull_case: tuple[TakeSignal, ...]  # signal == "positive"
    bear_case: tuple[TakeSignal, ...]  # signal in ("negative", "warning")
    neutral_notes: tuple[TakeSignal, ...]  # signal == "neutral" -- kept visible, not dropped
    verdict_score: float  # weighted average of signal scores, roughly -1.0 to +1.0
    verdict_label: str  # "Strong Fundamentals" | "Mixed Fundamentals" | "Weak Fundamentals"
    basis: str  # deterministic, human-readable trace of how verdict_score was computed

    # Evidence coverage (robustness phase, Step 3) -- observability only:
    # these do NOT feed verdict_score or verdict_label, which remain the
    # same weighted average over whichever dimensions ARE available. They
    # exist so "this verdict rests on all 3 dimensions" and "this verdict
    # rests on 1 of 3, because 2 are missing" are no longer indistinguishable
    # from the Take alone (see context.py's ContextSkipReason, Step 2).
    dimensions_expected: int  # topics that produced either an Insight or a ContextSkipReason
    dimensions_available: int  # topics that produced an Insight (== len(bull+bear+neutral))
    missing_dimensions: tuple[str, ...]  # topic names that were skipped, e.g. ("margin_trend",)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class BusinessQualityRead:
    """Milestone 09A: a read-only re-classification of an already-computed
    DealLensTake -- never a new computation. `quality` is derived from
    `verdict_score` via take.py's own `verdict_category()` (same
    thresholds, same formula); this dataclass adds nothing to Fundamentals'
    scoring, it only carries the category alongside its own coverage
    numbers so a downstream reader never has to re-parse `verdict_label`'s
    display string or lose track of how much evidence backed it.
    """

    period_type: str  # "FY" | "Q"
    fiscal_year: int
    end: str
    quality: str  # "strong" | "mixed" | "weak"
    dimensions_available: int  # carried through from DealLensTake, unmodified
    dimensions_expected: int  # carried through from DealLensTake, unmodified

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class ValuationRead:
    """Milestone 09A: translates each available ValuationInsight's
    metric-relative "high"/"fair"/"low" level into a cheap/rich/fair/mixed
    reading (src/synthesis.py) -- no numeric valuation score exists here or
    anywhere in this dataclass; `direction` is purely categorical.
    "unavailable" is represented by the ABSENCE of a ValuationRead (None),
    not a value inside one -- see synthesis.classify_valuation.
    """

    period_type: str  # "FY" | "Q"
    fiscal_year: int
    end: str
    direction: str  # "cheap" | "rich" | "fair" | "mixed"
    metrics_available: int
    metrics_expected: int
    missing_metrics: tuple[str, ...]  # e.g. ("pe_ratio",) when TTM EPS <= 0

    # Milestone 16.2. Which of the metrics behind this reading carry a
    # provenance flag of their own -- so every surface that shows the
    # aggregate can disclose it, including the company index, which loads
    # synthesis.json and nothing else.
    #
    # THE READING ITSELF IS UNCHANGED. `direction`, `metrics_available` and
    # `missing_metrics` are computed exactly as before; a flagged metric is
    # still counted and still contributes its direction. This field adds a
    # disclosure, not an exclusion, which is the decision taken for
    # aggregate valuation and recorded here next to the field it governs.
    #
    # THREE-VALUED ON PURPOSE. None means NOT ASSESSED -- a run that did not
    # look, or a record written before this field existed. An empty tuple
    # means assessed and nothing flagged. A consumer must never read None as
    # "clean"; the frontend says "procedencia no evaluada" for it.
    disclosed_metrics: tuple[str, ...] | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class OutOfPeriodValuation:
    """A valuation reading that exists but describes a DIFFERENT period than
    the one being read -- e.g. a quarterly P/E from 2021 beside a 2026
    quarter. It is kept (the history is real) and named, but it never feeds
    the reading for the period in front of the reader: a five-year-old
    multiple cannot say whether a company trades rich today."""

    metric: str
    end: str  # the period the reading actually describes

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class SynthesisResult:
    """Milestone 09A: describes the RELATIONSHIP between Business Quality
    and Valuation for one period -- never a combined investment score.
    Both axes are independently optional (None means that axis has no
    evidence for this period, not a degenerate "neutral" reading); `label`
    is plain text mechanically composed from each axis's own small
    category-to-phrase table (src/synthesis.py's `_compose_label`), never
    selected from a hand-written table of axis combinations.
    """

    period_type: str  # "FY" | "Q"
    fiscal_year: int
    end: str
    business_quality: BusinessQualityRead | None
    valuation: ValuationRead | None
    label: str  # e.g. "Strong business quality · Trading cheap relative to its own history"
    # Valuation readings left out of `valuation` because they describe an
    # earlier period than this one (see OutOfPeriodValuation). Empty means
    # every available reading matched this period.
    out_of_period_valuation: tuple[OutOfPeriodValuation, ...] = ()

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class EvidenceGap:
    """Milestone 12.1: a structured, persistable reason a CalculatedMetric,
    Insight, or ValuationInsight could not be produced -- built from
    calculations.SkipReason / context.ContextSkipReason (see each class's
    `to_evidence_gap()`), which already computed this detail but previously
    only ever printed it to the CLI and discarded it.

    Two granularities share this one shape rather than two separate
    dataclasses: a PERIOD-LEVEL gap (one per attempted calculation for one
    specific period, e.g. "Q 2022-09-30 pe_ratio: TTM EPS negative") sets
    `period_label`; a TOPIC-LEVEL gap (one per rule that couldn't produce an
    Insight/ValuationInsight for a whole period_type because too few
    period-level results exist, e.g. "pe_valuation Q: insufficient
    history") sets `topic` instead. A consumer should branch ONLY on
    `reason_code`, never infer meaning from which optional fields happen to
    be set beyond what that code defines.

    `reason_code` is one of:
      - "source_data_missing": the input fact itself was never reported by
        the upstream source (SEC XBRL or the cached market-price series)
        for this period -- not a computation failure, an absence upstream.
      - "insufficient_history": enough source data exists for some periods,
        but not enough successfully-computed observations exist to satisfy
        a trailing-window/baseline COUNT requirement (see
        `available_observations`/`required_observations`).
      - "invalid_metric_condition": the inputs were found and matched, but
        the result would be mathematically undefined or meaningless (e.g.
        negative TTM EPS makes P/E undefined) -- a deliberate guard, not
        missing data. See `condition`/`observed_value`.
      - "missing_dependency": a companion fact needed to compute or match
        this metric is absent for this period (e.g. no matching
        diluted_shares_outstanding), even though the primary fact exists.
        See `missing_input`.
      - "intentional_not_derived": DealLens deliberately chose not to
        derive a value from related data that does exist (e.g. never
        converting a YTD cash-flow figure into a discrete quarter) --
        distinct from all of the above because the data to derive it
        exists, DealLens's own design just declines to use it this way.
        NOTE: as of Milestone 12.1 this code is defined in the vocabulary
        but nothing yet detects/emits it -- see the module docstring in
        whichever pipeline stage adds that detection.
    """

    metric: str  # the CalculatedMetric/valuation metric key, e.g. "pe_ratio"
    period_type: str  # "FY" | "Q" -- never "instant-FY"/"instant-Q" (translated the same way DealLensTake is)
    reason_code: str
    detail: str  # the existing free-text message -- audit trail, never the primary signal to parse

    topic: str | None = None  # set for topic-level gaps only, e.g. "pe_valuation"
    period_label: str | None = None  # set for period-level gaps only, e.g. "Q 2024-03-31"
    # Milestone 16.1 (publication integrity). The MACHINE key for the same
    # period `period_label` names in prose. A consumer joining a gap to a
    # rendered series needs (metric, period_type, end) -- the same triple
    # sync_data.derivation_key already uses -- and `period_label` cannot
    # supply it: "Q 2009-12-31" ends in an ISO date but "FY2008" carries
    # only a fiscal year, which for AAPL, NKE, MU and SBUX is not the
    # calendar year of `end`. Parsing the label would mis-join those
    # companies silently, so the engine emits the key instead of teaching
    # the client to guess it.
    #
    # None for a topic-level gap, which describes a whole period_type
    # rather than a period, and for the few period-level sites that fail
    # before a period is identified. A consumer must treat None as "no
    # reason recorded for this period", never as a match.
    end: str | None = None

    source_system: str | None = None  # "sec_xbrl" | "market_data" -- source_data_missing only
    missing_input: str | None = None  # concept/metric key -- source_data_missing, missing_dependency
    available_observations: int | None = None  # insufficient_history only
    required_observations: int | None = None  # insufficient_history only
    observed_value: float | None = None  # invalid_metric_condition only
    condition: str | None = None  # invalid_metric_condition only, e.g. "non_positive_ttm_eps"
    available_alternative: str | None = None  # intentional_not_derived only

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class DealLensRead:
    """Milestone 12.2: the deterministic interpretive layer above Synthesis.

    Read does not discover new information or re-derive a categorical read
    of its own -- `headline` is always exactly `synthesis.label`,
    unmodified. Computing that same Business-Quality x Valuation
    intersection a second way here would eventually drift from
    src/synthesis.py's `_compose_label`; reusing it verbatim makes that
    structurally impossible rather than a convention to remember. Read's
    only new contribution is the evidence-quality layer that doesn't exist
    anywhere else: `evidence_status` (mechanically built from the coverage
    counts already on `synthesis.business_quality`/`.valuation`) and
    `caveats` (0+ plain-language sentences, each built from a persisted,
    topic-level EvidenceGap -- see src/read.py's join/filter logic, which
    elevates a Level 1 root cause into ONE caveat per topic rather than
    dumping every period-level gap).

    No numeric confidence field, by design: `evidence_status` and the
    coverage integers it's built from are the only "how much to trust
    this" signal, matching every other axis in this project."""

    period_type: str  # "FY" | "Q"
    fiscal_year: int
    end: str

    synthesis: SynthesisResult  # embedded whole, never re-derived

    headline: str  # == synthesis.label, unmodified
    evidence_status: str  # mechanically composed coverage sentence
    caveats: tuple[str, ...]  # empty when both axes are fully covered and agree

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class CrossMetricInsight:
    """Milestone 13: describes an observable RELATIONSHIP between two
    already-computed signals (two Insights, or one Insight and one
    ValuationInsight) -- never a new computation, never fed back into
    verdict_score, Business Quality, Valuation, or Synthesis. Sits
    entirely parallel to Synthesis/Read: those describe the relationship
    between the two AXES (Business Quality x Valuation); this describes
    relationships between individual METRICS within or across those axes.

    `primary`/`secondary` embed the source signal objects whole -- same
    precedent as SynthesisResult embedding BusinessQualityRead/
    ValuationRead, and DealLensRead embedding SynthesisResult -- so this
    never duplicates or summarizes evidence, only references it. Typed as
    a union (`Insight | ValuationInsight`) even though every Milestone 13
    rule but one pairs two Insights: `rule_leverage_vs_valuation` already
    pairs an Insight with a ValuationInsight, and this keeps any future
    Fundamentals-Valuation pairing (e.g. Cash Flow Health x FCF Yield) a
    same-shape addition, not a schema change.

    `kind` is "reinforcement" (both signals point the same favorable
    direction), "divergence" (the signals point in different or opposing
    directions), or "mechanical" (a structural cross-check, e.g. Leverage
    vs Price-to-Book, where the point isn't agreement/disagreement but
    "this reading should be considered alongside that other one").

    Every rule requires both signals to share the exact same `end` date,
    not just the same `period_type` -- see src/cross_context.py's
    module docstring for why this matters (cash_flow_health's `end` can
    lag other Fundamentals topics within the same period_type)."""

    relationship: str  # stable id, e.g. "growth_vs_profitability"
    kind: str  # "reinforcement" | "divergence" | "mechanical"
    period_type: str  # "FY" | "Q"
    fiscal_year: int
    end: str
    headline: str  # plain-language description of the relationship -- never causal, never advice
    primary: Insight | ValuationInsight
    secondary: Insight | ValuationInsight

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class SignalTransition:
    """Milestone 15: how one topic's Insight changed between the current
    period and the one immediately before it -- built by src/diff.py
    re-running context.generate_insights against a dataset with the most
    recent CalculatedMetric per (metric, period_type) removed (the "time
    travel" mechanism; see src/diff.py's module docstring), never a
    second, separately-maintained classifier.

    `signal_change` ranks the same 4 Insight.signal values every rule
    already produces (negative < warning < neutral < positive) --
    "upgrade" (rank increased), "downgrade" (rank decreased), or
    "unchanged" (same rank, which for exactly 4 discrete values means the
    same signal string). `value_delta`/`value_pct_change` are always
    populated regardless of `signal_change`: a signal can stay "positive"
    while the underlying number moves meaningfully, and that movement is
    real evidence worth keeping even when the category didn't flip --
    never discarded just because the categorical label didn't move,
    matching this project's evidence-preserving posture everywhere else.
    No materiality threshold is applied to the delta -- that's a display
    decision, not a computation this layer should be inventing precision
    for (see EvidenceGap's own rejection of a numeric confidence score)."""

    topic: str
    metric: str
    period_type: str  # "FY" | "Q"
    signal_change: str  # "upgrade" | "downgrade" | "unchanged"
    current: Insight  # embedded whole, never re-derived
    previous: Insight  # embedded whole, never re-derived
    value_delta: float
    value_pct_change: float | None  # None when the previous value is zero -- same zero-guard as compute_yoy_growth
    # Milestone 15: a single, mechanically-composed plain-English sentence
    # (topic label + signal_change verb + old/new signal words) -- never a
    # hand-authored per-case string, same discipline as every other
    # category-to-phrase table in this project.
    friendly_explanation: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class PeriodDiff:
    """Milestone 15: one period_type's full "what changed" picture --
    absent entirely (not persisted) when there's no valid previous period
    to compare against (e.g. a company's very first tracked period),
    mirroring SynthesisResult's own "no anchor, no result" rule.

    `transitions` includes only topics with a real Insight on BOTH sides
    -- a topic missing from it means that specific comparison isn't
    available this time (current or previous side gapped), never
    represented as "unchanged", which would misrepresent absence as an
    observation."""

    period_type: str  # "FY" | "Q"
    current_end: str
    previous_end: str
    # Milestone 15.1: whether `previous_end` is the period immediately
    # before `current_end` (one fiscal year back for FY, one quarter back
    # for Q) or an earlier one found because the immediately-prior period
    # wasn't itself comparable (e.g. KO Q, ~2 quarters apart -- see
    # src/diff.py's _is_adjacent). Purely a date-proximity classification
    # for display; the diff itself is computed identically either way --
    # "previous available comparable period" was already correct, this
    # only makes that fact explicit instead of leaving the frontend to
    # assume strict adjacency from two raw dates.
    previous_period_adjacent: bool
    verdict_score_delta: float  # pure subtraction of two already-computed DealLensTake.verdict_score values
    transitions: tuple[SignalTransition, ...]

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class CompanyInfo:
    """Identifies which company a pipeline run's output belongs to.

    Milestone 06: company identity was previously a hardcoded frontend
    string ("MELI" / "MercadoLibre, Inc." / "CIK 1099590" in Header.tsx)
    rather than data. This makes it data -- generated by every run_*.py
    script and consumed by the frontend -- so the same frontend renders
    correctly for whichever company it was pointed at.
    """

    ticker: str  # e.g. "MELI" -- as supplied on the command line
    name: str  # SEC's own `entityName` for this CIK, e.g. "MercadoLibre, Inc."
    cik: int

    def to_dict(self) -> dict:
        return asdict(self)
