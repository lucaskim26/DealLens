"""Milestone 15.7: recover the discrete quarters SEC filers never tagged.

THE PROBLEM
-----------
Most filers tag a discrete quarter only for Q1. Q2 and Q3 arrive as
year-to-date cumulatives ("six months ended", "nine months ended") and Q4
exists only inside the annual figure. Nothing in the filings is missing --
the quarter is simply expressed as a difference rather than stated
outright.

Until now DealLens refused to compute that difference (M12.1 recorded the
refusal honestly as `intentional_not_derived`). The cost was measured
before this module was written: for cash flow, EVERY one of the 16 covered
companies had a quarterly history consisting of Q1s roughly 364 days
apart, because Q1 was the only quarter anyone tagged directly. A trend
built from those points is a trend across years, not across quarters.

THE FIX, AND ITS LIMIT
----------------------
Q2 = H1 - Q1 is exact arithmetic on two reported facts, not an estimate.
So this module computes it -- under guards, and never silently: every fact
produced here carries a `Derivation` recording the method and both source
facts, and `NormalizedFact.derivation is None` remains the definition of
"the filer reported this directly."

The milestone's governing principle, which every change here respects:

    M15.7 adds facts. It changes no rule, threshold, weight,
    classification function, or wording.

Nothing downstream was taught to treat a derived fact differently. The
extra quarters simply flow into the same calculations, the same rules and
the same thresholds that were already there. That is deliberate: it means
any change in DealLens's conclusions after this milestone is attributable
to more evidence, never to changed judgment. `derive_quarterly_facts` is
gated behind `normalize_all(..., derive=False)` precisely so that claim
can be proven by regenerating with derivation off and diffing.

THE FIVE PRINCIPLES (the user's, adopted verbatim as the module contract)
------------------------------------------------------------------------
1. Reported is not Derived -- `derivation` distinguishes them, always.
2. Every derivation stores its provenance -- both operands, with values
   and accession numbers, so the arithmetic is restatable from the record.
3. Only explicitly defined derivations are allowed -- `_METHODS` is the
   whole vocabulary; there is no general-purpose subtraction path.
4. Restatements block potentially inconsistent derivations -- guard 4.
5. Never derive from derived data -- guard 5, which keeps every derived
   value exactly one subtraction away from filed facts and makes error
   accumulation across a chain structurally impossible.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta

from .models import Derivation, DerivationOperand, NormalizedFact

# Guard 1. Subtraction is only meaningful for FLOW metrics -- quantities
# that accumulate over a period, so that a year-to-date figure genuinely is
# the sum of its quarters.
#
# Deliberately excluded, and why:
#   - every balance_sheet metric: a stock, not a flow. Total assets at the
#     half-year is not "Q1 assets + Q2 assets"; subtracting them yields a
#     change in balance, which is a different quantity that would then be
#     labelled as if it were the balance itself.
#   - diluted_eps and diluted_shares_outstanding: weighted averages over
#     the period. H1 EPS is not Q1 EPS + Q2 EPS, and the difference of two
#     weighted averages is not the average over the remaining window.
_DERIVABLE_METRICS = frozenset(
    {
        "revenue",
        "gross_profit",
        "operating_income",
        "net_income",
        "cash_flow_from_operations",
        "capital_expenditures",
    }
)


@dataclass(frozen=True)
class _Operand:
    """How to find one side of a subtraction: a period_type plus the
    fiscal_period label that period_type must carry. Both are required --
    period_type alone would happily match the wrong quarter."""

    period_type: str
    fiscal_period: str


@dataclass(frozen=True)
class _Method:
    """One legal derivation. Principle 3: if it isn't in `_METHODS`, it
    cannot happen -- there is no fallback that subtracts arbitrary pairs."""

    name: str
    target_fiscal_period: str  # the quarter this produces
    minuend: _Operand  # the longer, enclosing period
    subtrahend: _Operand  # the shorter period to remove from it


# The only three derivations DealLens performs. Each removes a shorter
# year-to-date span from the next longer one, both measured from the same
# fiscal-year start, leaving exactly the quarter between them.
_METHODS: tuple[_Method, ...] = (
    _Method("ytd_subtraction", "Q2", _Operand("YTD-H1", "Q2"), _Operand("Q", "Q1")),
    _Method("ytd_subtraction", "Q3", _Operand("YTD-9M", "Q3"), _Operand("YTD-H1", "Q2")),
    _Method("ytd_subtraction", "Q4", _Operand("FY", "FY"), _Operand("YTD-9M", "Q3")),
)

# Guard 8. A derived span must actually look like a quarter. These are
# normalize.classify_duration_days' own `_Q_DAYS` bounds, applied to the
# result rather than to a filed period: a pair that passes every other
# guard but leaves a 130-day gap is evidence of a period boundary this
# module has misread, not a quarter worth publishing.
_Q_DAYS = (75, 100)

# Guard 4 blocks `material_restatement` operands outright. `precision_change`
# is permitted -- by definition the underlying reported amount is unchanged
# and only its rounding differs -- but which operands carried one is
# recorded on the operand, so the residual risk stays visible rather than
# being absorbed into a clean-looking derived number.
_BLOCKING_REVISION = "material_restatement"


def _to_operand(role: str, fact: NormalizedFact) -> DerivationOperand:
    return DerivationOperand(
        role=role,
        period_type=fact.period_type,
        fiscal_period=fact.fiscal_period,
        end=fact.end,
        value=fact.value,
        accession_number=fact.accession_number,
        revision_type=fact.revision_type,
    )


def _index(
    facts: list[NormalizedFact], stats: dict
) -> dict[tuple[str, str, str], NormalizedFact]:
    """(start, period_type, fiscal_period) -> fact.

    Keyed on the period's own START DATE, not on `fiscal_year`. That is
    deliberate and load-bearing. A year-to-date figure and the quarter
    inside it are only comparable when both are measured from the same
    first day, and the fiscal-year LABEL is not a reliable stand-in for
    that: across the 16 covered companies there are 40 places where one
    `fiscal_year` label carries two periods of the same type from two
    different fiscal years (35 in NVDA alone, 5 in T). Keying on the label
    would let a dict silently keep whichever of the two came last and pair
    it with an operand from the other year -- and because both operands
    would then share a label, the fiscal-year guard would wave it through.

    Keying on `start` makes that impossible by construction rather than by
    a check that runs afterwards. The fiscal-year labels are still compared
    below, but as a cross-check, no longer as the thing holding the pairing
    together.

    Facts with `fiscal_period is None` are dropped rather than defaulted:
    guard 3. normalize.py sets it to None exactly when no occurrence of the
    fact could be trusted to say which quarter it belongs to, and a
    derivation keyed on a guessed quarter is precisely the kind of
    confident-but-unfounded output this project exists to avoid. (176
    cash-flow facts across the 16 companies are in this state.)"""
    out: dict[tuple[str, str, str], NormalizedFact] = {}
    ambiguous: set[tuple[str, str, str]] = set()
    for f in facts:
        if f.fiscal_period is None or f.start is None:
            continue
        key = (f.start, f.period_type, f.fiscal_period)
        if key in out and out[key].end != f.end:
            # Two facts claiming the same period type, the same first day
            # and the same quarter label, yet ending on different days. One
            # of them is wrong and nothing here can tell which, so neither
            # is used as an operand.
            ambiguous.add(key)
        out[key] = f
    for key in ambiguous:
        del out[key]
        stats["ambiguous_operand"] += 1
    return out


def _covered_quarter_ends(facts: list[NormalizedFact]) -> set[str]:
    """End dates already covered by a discrete quarterly fact.

    Guard 7 is checked against dates, not labels, because a reported
    quarter with `fiscal_period is None` still occupies its period -- it is
    invisible to the label index above but must still block a derivation
    that would produce a second, competing fact for the same span."""
    return {f.end for f in facts if f.period_type == "Q"}


def _derive_metric(
    metric: str, facts: list[NormalizedFact], stats: dict
) -> list[NormalizedFact]:
    if metric not in _DERIVABLE_METRICS:  # guard 1
        return []

    by_period = _index(facts, stats)
    covered_ends = _covered_quarter_ends(facts)
    # Each candidate fiscal-year start day. Both operands of a derivation
    # must be measured from it, which is what makes them nest.
    year_starts = sorted({start for start, _, _ in by_period})
    derived: list[NormalizedFact] = []

    for year_start in year_starts:
        for method in _METHODS:
            minuend = by_period.get(
                (year_start, method.minuend.period_type, method.minuend.fiscal_period)
            )
            subtrahend = by_period.get(
                (year_start, method.subtrahend.period_type, method.subtrahend.fiscal_period)
            )
            if minuend is None or subtrahend is None:
                stats["missing_operand"] += 1
                continue

            # Guard 2. Both operands run from the same first day, so they
            # should also agree on which fiscal year that day belongs to.
            # Where they disagree, one of the two labels is wrong and the
            # pairing is not trustworthy enough to publish.
            if minuend.fiscal_year != subtrahend.fiscal_year:
                stats["fiscal_year_mismatch"] += 1
                continue

            # Guard 5. Principle 5: an operand that was itself derived is
            # refused, so no derived value is ever more than one
            # subtraction from filed facts. Q3 = 9M - H1 would happily
            # accept a derived H1 and compound whatever produced it.
            if minuend.derivation is not None or subtrahend.derivation is not None:
                stats["derived_operand"] += 1
                continue

            # Guard 4.
            if _BLOCKING_REVISION in (minuend.revision_type, subtrahend.revision_type):
                stats["restated_operand"] += 1
                continue

            # Guard 6. The subtrahend must be a genuine prefix of the
            # minuend. Sharing a first day is now structural -- it is the
            # index key -- so what remains is that the minuend must genuinely
            # extend past it, leaving a positive span to name.
            if minuend.end <= subtrahend.end:
                stats["not_nested"] += 1
                continue

            start = (date.fromisoformat(subtrahend.end) + timedelta(days=1)).isoformat()
            days = (date.fromisoformat(minuend.end) - date.fromisoformat(start)).days + 1

            # Guard 8.
            if not (_Q_DAYS[0] <= days <= _Q_DAYS[1]):
                stats["implausible_length"] += 1
                continue

            # Guard 7. Never shadow a fact the filer actually reported: if
            # the discrete quarter exists, it wins, and this module has
            # nothing to add.
            if minuend.end in covered_ends:
                stats["already_reported"] += 1
                continue

            if minuend.concept != subtrahend.concept:
                # Not blocking, but counted: the two sides came from
                # different XBRL concepts mapped to the same DealLens
                # metric. Worth watching in the regeneration report.
                stats["concept_mismatch"] += 1

            derived.append(
                replace(
                    minuend,
                    period_type="Q",
                    fiscal_period=method.target_fiscal_period,
                    start=start,
                    end=minuend.end,
                    value=minuend.value - subtrahend.value,
                    # A derived fact has no revision history of its own; it
                    # never appeared in a filing to be revised. What its
                    # operands' revision states were is preserved on the
                    # operands themselves.
                    revision_type="none",
                    original_value=None,
                    original_form=None,
                    original_filed=None,
                    original_accession_number=None,
                    derivation=Derivation(
                        method=method.name,
                        operands=(
                            _to_operand("minuend", minuend),
                            _to_operand("subtrahend", subtrahend),
                        ),
                    ),
                )
            )
            # `replace(minuend, ...)` keeps form/filed/accession_number
            # from the minuend -- the later of the two filings, and the one
            # whose publication makes the quarter knowable. Those fields
            # are not the authoritative provenance for a derived fact;
            # `derivation` is, and it names both filings.

            stats["derived"] += 1
            stats["by_quarter"][method.target_fiscal_period] += 1
            covered_ends.add(minuend.end)

    return derived


def derive_quarterly_facts(
    facts_by_metric: dict[str, list[NormalizedFact]],
) -> tuple[dict[str, list[NormalizedFact]], dict]:
    """Add derived discrete quarters to a normalized fact set.

    Returns (facts_by_metric, stats). The input mapping is not mutated;
    each metric's list is rebuilt sorted by `end` so derived quarters take
    their place in the timeline rather than being appended at the end.
    """
    stats: dict = {
        "derived": 0,
        "missing_operand": 0,
        "derived_operand": 0,
        "restated_operand": 0,
        "not_nested": 0,
        "fiscal_year_mismatch": 0,
        "ambiguous_operand": 0,
        "implausible_length": 0,
        "already_reported": 0,
        "concept_mismatch": 0,
        "by_quarter": {"Q2": 0, "Q3": 0, "Q4": 0},
        "by_metric": {},
    }

    out: dict[str, list[NormalizedFact]] = {}
    for metric, facts in facts_by_metric.items():
        new_facts = _derive_metric(metric, facts, stats)
        if not new_facts:
            # Left untouched, not re-sorted: a metric that gained nothing
            # must serialize byte-identically to how it did before this
            # module existed, so a diff of the regenerated artifacts shows
            # only real additions and never incidental reordering.
            out[metric] = facts
            continue
        stats["by_metric"][metric] = len(new_facts)
        out[metric] = sorted([*facts, *new_facts], key=lambda f: (f.end, f.period_type))

    return out, stats
