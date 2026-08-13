"""Normalized fact representation.

This is the shape the future DealLens application is meant to consume:
one record per (metric, period), with enough provenance to trace any
number back to the exact SEC filing and XBRL tag it came from.

Note on `filing_fiscal_year` / `filing_fiscal_period`: SEC's `fy`/`fp`
fields describe the fiscal year/period of the FILING that reported a fact,
not of the fact's own period. A 2023 figure re-reported as a comparative in
a 2025-filed 10-K carries fy=2025 in SEC's data. Use `fiscal_year`,
`period_type`, `start`, and `end` -- all derived from the fact's own dates
-- to identify what period a record actually covers; treat the filing_*
fields as provenance only.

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
class NormalizedFact:
    metric: str  # e.g. "revenue"
    label: str  # e.g. "Revenue"
    statement: str  # "income_statement" | "balance_sheet" | "cash_flow"
    concept: str  # actual XBRL concept used, e.g. "Revenues"
    unit: str  # "USD" | "USD/shares"
    period_type: str  # "FY" | "Q" | "YTD-H1" | "YTD-9M" | "instant-FY" | "instant-Q"
    fiscal_year: int  # calendar year of `end` (MELI's fiscal year = calendar year)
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

    def to_dict(self) -> dict:
        return asdict(self)
