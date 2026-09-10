"""Milestone 15.9: make `diluted_shares_outstanding` safe to divide by.

THE PROBLEM
-----------
Market Cap = price x diluted shares underpins Price-to-Book and FCF Yield.
The share count comes from a single SEC concept
(WeightedAverageNumberOfDilutedSharesOutstanding), which is the right
concept -- but the values arrive with three distinct defects, and two of
them are already visible on published pages:

  KO   fcf_yield     Q 2017-03-31 = 29,452.64   (a yield of 2,945,264%)
  KO   price_to_book Q 2017-03-31 =      0.0000 (Coca-Cola at zero x book)
  AAPL price_to_book FY 2012-09-29 =    32.29   (neighbouring quarters: ~4.7)

Three causes, which need three different responses:

1. UNIT ERRORS. A filer tags the same period twice, once in units and once
   in millions. KO's Q1 2017 diluted shares are 4,334,000,000 in the
   original 10-Q and 4,334 in a 2018 comparative -- identical period,
   identical concept, identical `unit: "shares"`, exactly 10^6 apart.
   normalize.py's "a later filing corrects an earlier one" rule then picks
   whichever happened to come last, which is right about half the time.

2. SPLIT-BASIS MIXING. After a stock split, later filings restate earlier
   periods onto the new basis while the original filings keep the old one.
   Both values are correct; they are not comparable. AAPL's FY2012 share
   count is post-7:1 (6.6bn) while its FY2012 price is pre-split ($576),
   and multiplying them overstates market cap sevenfold.

3. SINGLE-OCCURRENCE SUSPECTS. A period tagged only once, at a scale that
   disagrees with that fiscal year's annual figure by a power of ten.
   There is no second reading to choose between.

WHAT THIS MODULE DOES, AND REFUSES TO DO
----------------------------------------
Only (1) is corrected, and only where the evidence decides it: two
readings of one period exist, they differ by a power of ten, and diluted
EPS does NOT move inversely between them. That last test is what separates
a unit error from a stock split -- a split restates EPS by 1/k because
EPS = net income / shares, while a mis-scaled share tag leaves the EPS tag
untouched. Choosing the non-anomalous reading is selecting between two
recorded observations on evidence, not inventing a value, and the rejected
observation is preserved in `ScaleCorrection`.

Everything else is refused rather than repaired. (2) and (3) are detected
and the affected calculation is skipped with an EvidenceGap; the facts
themselves are never modified, deleted, or rescaled. There is no evidence
in SEC data saying which basis a price series is quoted on, so "adjust the
share count to match" would be a guess, and this project does not guess.
"""

from __future__ import annotations

from dataclasses import replace

from .models import NormalizedFact, ScaleCorrection

# A scale defect is a power of ten. 5% tolerance absorbs the genuine
# period-to-period drift that rides along with the mis-scaling (a quarter
# tagged in thousands is not exactly 1000x its annual figure, because the
# share count really did move between the two periods).
_SCALE_FACTORS = (1e3, 1e6, 1e9)
_SCALE_TOLERANCE = 0.05

# A split restates EPS by 1/k. 15% tolerance because reported EPS is rounded
# to cents, so on a small EPS the implied ratio is coarse.
_INVERSE_TOLERANCE = 0.15

# Below this, a difference between two share observations is ordinary
# revision noise rather than a scale or split event.
_MATERIAL_RATIO = 1.5

# A share count differing from its temporal neighbours by this much is on a
# different split basis. Real quarter-to-quarter drift is a few percent;
# the smallest split anyone in this universe executed is 2:1.
_BASIS_RATIO = 1.8
# +-3 facts, and at least 3 of them must exist. A narrower window is not
# robust: with only two neighbours the median can land ON the outlier, so an
# isolated post-split figure makes its own pre-split neighbours look wrong.
_BASIS_NEIGHBOURS = 3
_BASIS_MIN_NEIGHBOURS = 3


def _is_scale_factor(ratio: float) -> bool:
    r = max(ratio, 1 / ratio) if ratio else 0
    return any(abs(r - f) / f < _SCALE_TOLERANCE for f in _SCALE_FACTORS)


def _moved_inversely(share_ratio: float, eps_fact: NormalizedFact | None) -> bool:
    """Did diluted EPS move by 1/k across the same revision? That is the
    signature of a stock split, and it means BOTH observations are correct
    on their own basis -- nothing to correct."""
    if eps_fact is None or not eps_fact.original_value or not eps_fact.value:
        return False
    expected = 1 / share_ratio
    actual = eps_fact.value / eps_fact.original_value
    return abs(actual - expected) / abs(expected) < _INVERSE_TOLERANCE


def apply_confirmed_unit_corrections(
    facts_by_metric: dict[str, list[NormalizedFact]],
) -> tuple[dict[str, list[NormalizedFact]], dict]:
    """Rule R1+R2. Select the correct-scale reading where two exist.

    Applies ONLY when all three hold:
      - the period has two recorded observations (revision_type != "none",
        so `original_value` preserves the other one),
      - they differ by a power of ten,
      - diluted EPS did not move inversely (so it is not a split).

    The anomalous reading is identified as the one whose magnitude
    disagrees with the fiscal year's other share facts -- not by assuming
    "bigger is right", which would be wrong for a reverse split.
    """
    shares = facts_by_metric.get("diluted_shares_outstanding", [])
    if not shares:
        return facts_by_metric, {"corrected": 0, "by_company_period": []}

    eps_index = {
        (f.period_type, f.end): f for f in facts_by_metric.get("diluted_eps", [])
    }
    # Typical magnitude for this filer, from facts that were never revised
    # and so cannot themselves be the anomaly.
    stable = [f.value for f in shares if f.revision_type == "none" and f.value > 0]
    reference = sorted(stable)[len(stable) // 2] if stable else None

    corrected: list[NormalizedFact] = []
    log: list[str] = []
    for fact in shares:
        other = fact.original_value
        if not other or not fact.value or fact.value <= 0 or other <= 0:
            corrected.append(fact)
            continue
        ratio = fact.value / other
        if _MATERIAL_RATIO > ratio > 1 / _MATERIAL_RATIO:
            corrected.append(fact)
            continue
        if not _is_scale_factor(ratio):
            corrected.append(fact)
            continue
        if _moved_inversely(ratio, eps_index.get((fact.period_type, fact.end))):
            corrected.append(fact)  # a split; both readings are valid
            continue
        if reference is None:
            corrected.append(fact)
            continue
        # Whichever reading sits closer to this filer's normal magnitude is
        # the one on the right scale. Decided by evidence, not by sign.
        keep_selected = abs(fact.value - reference) <= abs(other - reference)
        if keep_selected:
            corrected.append(fact)
            continue
        corrected.append(
            replace(
                fact,
                value=other,
                form=fact.original_form or fact.form,
                filed=fact.original_filed or fact.filed,
                accession_number=fact.original_accession_number or fact.accession_number,
                scale_correction=ScaleCorrection(
                    rule="R1+R2",
                    scale_factor=max(ratio, 1 / ratio),
                    selected_value=other,
                    selected_accession_number=fact.original_accession_number or "",
                    rejected_value=fact.value,
                    rejected_accession_number=fact.accession_number,
                    evidence=(
                        "two observations of this period differ by a power of ten "
                        "while diluted EPS does not move inversely, so the difference "
                        "is a unit-scale tagging error rather than a stock split"
                    ),
                ),
            )
        )
        log.append(f"{fact.period_type} {fact.end}")

    out = dict(facts_by_metric)
    out["diluted_shares_outstanding"] = corrected
    return out, {"corrected": len(log), "by_company_period": log}


def share_integrity_gaps(
    facts_by_metric: dict[str, list[NormalizedFact]],
) -> dict[tuple[str, str], tuple[str, str]]:
    """Rules R3 and R4, for the consumption side.

    Returns (period_type, end) -> (condition, human explanation) for every
    share fact a valuation calculation must NOT use. Nothing is modified;
    the caller skips and records an EvidenceGap.
    """
    shares = [f for f in facts_by_metric.get("diluted_shares_outstanding", []) if f.value > 0]
    gaps: dict[tuple[str, str], tuple[str, str]] = {}
    if not shares:
        return gaps

    # --- R3: single-occurrence scale suspects -----------------------------
    # No second reading exists, so there is nothing to select between. The
    # only available cross-check is the fiscal year's annual figure.
    annual = {
        f.fiscal_year: f.value for f in shares if f.period_type == "FY" and f.value > 0
    }
    for fact in shares:
        if fact.period_type not in ("Q", "YTD-H1", "YTD-9M"):
            continue
        if fact.scale_correction is not None:
            continue  # already resolved by R1+R2
        reference = annual.get(fact.fiscal_year)
        if not reference:
            continue
        ratio = max(reference, fact.value) / min(reference, fact.value)
        if ratio > _MATERIAL_RATIO and (_is_scale_factor(ratio) or ratio > 200):
            gaps[(fact.period_type, fact.end)] = (
                "share_count_scale_suspect",
                f"the diluted share count for this period ({fact.value:,.0f}) differs from "
                f"this fiscal year's annual figure ({reference:,.0f}) by a factor of "
                f"{ratio:,.0f}; only one observation exists, so the correct scale cannot "
                f"be established from the filings",
            )

    # --- R4: split-basis mixing -------------------------------------------
    # A share count that disagrees with its own temporal neighbours by a
    # split-sized factor sits on a different basis than the periods around
    # it -- and than the price series it would be multiplied by.
    ordered = sorted(shares, key=lambda f: (f.end, f.period_type))
    for i, fact in enumerate(ordered):
        neighbours = [
            f.value
            for f in ordered[max(0, i - _BASIS_NEIGHBOURS): i + _BASIS_NEIGHBOURS + 1]
            if f is not fact and f.value > 0
        ]
        if len(neighbours) < _BASIS_MIN_NEIGHBOURS:
            continue
        local = sorted(neighbours)[len(neighbours) // 2]
        ratio = max(local, fact.value) / min(local, fact.value)
        if ratio < _BASIS_RATIO:
            continue
        key = (fact.period_type, fact.end)
        if key in gaps:
            continue  # an R3 scale suspect is the more specific finding
        gaps[key] = (
            "share_count_basis_mismatch",
            f"the diluted share count for this period ({fact.value:,.0f}) differs from "
            f"neighbouring periods (~{local:,.0f}) by a factor of {ratio:,.1f}, indicating "
            f"it is stated on a different post-split basis; combining it with a market "
            f"price would misstate market capitalisation",
        )
    return gaps
