# DealLens -- Milestone 01: SEC Data Ingestion for MELI

A small, dependency-free prototype that pulls MercadoLibre's (MELI, CIK
1099590) financial statement data from SEC EDGAR's XBRL company-facts API
and normalizes it into a consistent internal representation.

Scope is intentionally narrow: this proves DealLens *can* reliably retrieve
and normalize SEC data. No ratios, no database, no frontend -- see
"Out of scope" below.

## Run it

```
python3 run_meli_ingestion.py
```

Add `--refresh` to force a fresh download instead of using the cached raw
JSON in `data/raw/`.

The only optional dependency is `certifi` (`pip install -r requirements.txt`),
needed on some macOS Python installs whose default SSL context can't verify
`data.sec.gov`'s certificate. Everything else is standard library.

## File structure

```
src/
  sec_client.py     SEC EDGAR HTTP client: User-Agent header, raw-response caching
  concept_map.py    metric -> ordered list of candidate XBRL concepts (documented fallback rule)
  normalize.py       period classification, provenance/restatement handling, extraction
  models.py          NormalizedFact -- the record shape downstream code consumes
run_meli_ingestion.py   entry point: fetch -> normalize -> save -> report
tests/
  test_normalize.py  provenance/restatement rule coverage
data/
  raw/               unmodified SEC companyfacts JSON (source of truth)
  normalized/        MELI_normalized.json and .csv (derived output)
```

Run tests with:

```
python3 -m unittest discover -s tests
```

## Rules implemented (and why)

**1. XBRL concept fallback.** Filers don't all tag the same economic concept
with the same XBRL tag, and a filer's own tag can change over time (MELI's
Revenue moved from `Revenues` to `RevenueFromContractWithCustomerExcludingAssessedTax`
around ASC 606 adoption). Each metric has an ordered candidate list
(`src/concept_map.py`); the first candidate that covers a given period wins
it. Which concept actually supplied each period is recorded on every
normalized fact -- nothing is blended or inferred.

**2. Annual vs. quarterly vs. YTD.** SEC duration facts (income statement,
cash flow) carry `start`/`end` dates but no explicit flag for "discrete
quarter" vs. "year-to-date cumulative." We classify by elapsed days:
~365d -> `FY`, ~90d -> `Q`, ~181d -> `YTD-H1`, ~273d -> `YTD-9M`. YTD periods
are kept in their own bucket and never merged into or mistaken for a
discrete quarter -- e.g. MELI's cash flow statement only tags a discrete
quarterly operating cash flow figure for Q1; Q2 and Q3 only get YTD-H1 and
YTD-9M facts (this is normal -- GAAP cash flow statements in 10-Qs are
YTD-only by convention), and the tool reports that honestly rather than
inventing a discrete-quarter number by subtraction. Anything outside these
day-count windows is dropped, not guessed at.

**3. Provenance vs. restatement.** SEC re-reports the same (concept, period)
fact across multiple filings -- most often because GAAP comparative
statements require repeating a prior period's figure in later filings (a
fiscal year-end balance is repeated as the "prior period" column in every
10-Q filed the following year). That repetition is **not** a restatement.
An earlier version of this rule treated "most recently filed" as always
authoritative, which meant a normal comparative re-report could silently
overwrite a fact's provenance with a later filing's, even when the value
never changed (caught during a validation audit: all 6 balance-sheet
metrics' "latest FY" record was citing a Q2 10-Q instead of the original
10-K, despite an identical value). The corrected rule: group by (concept,
start, end) in filed-date order, and classify the earliest-vs-latest
occurrence into `NormalizedFact.revision_type`, one of three states:

  - **`"none"`** -- identical value everywhere. Keep the **earliest**
    (original) filing's provenance (`form`/`filed`/`accession_number`).
  - **`"precision_change"`** -- the value differs, but only because a later
    filing reports the same figure at a coarser rounding unit (e.g. an
    exact-dollar amount later rounded to the nearest thousand). SEC's
    `companyfacts` API does not expose the XBRL `decimals` attribute that
    would state a fact's precision directly (confirmed: no `decimals` or
    `precision` field appears anywhere in the raw response), so precision
    is *inferred* from the trailing zeros in each reported value
    (`_implied_precision` in `normalize.py`). A difference is classified
    `precision_change` only if **both** hold: the later value's implied
    precision is strictly coarser than the original's, **and** the gap
    between them is strictly smaller than that coarser unit (i.e. fully
    explained by rounding/truncation error). This is a hard boundary
    derived from the data itself, not a chosen percentage tolerance --
    deliberately, so a real difference is never hidden just for being
    numerically small (e.g. two facts differing by exactly $1 at
    *unchanged* precision are still `material_restatement`).
  - **`"material_restatement"`** -- the value differs and precision alone
    doesn't explain it. The latest value is selected as current.

  Whenever `revision_type != "none"`, the original filing's value and
  provenance are preserved (`original_value`, `original_form`,
  `original_filed`, `original_accession_number`) rather than discarded --
  including for `precision_change`, so the exact originally-filed figure
  is never lost even when judged immaterial.

**4. Source form filtering.** Only `10-K`, `10-K/A`, `10-Q`, `10-Q/A` facts
are used. SEC's API also returns XBRL facts tagged in unrelated filing
types -- e.g. DEF 14A proxy statements re-tag `NetIncomeLoss` for their
pay-versus-performance table using the same period dates as the 10-K. Left
unfiltered, a later-filed proxy fact could be mistaken for a restatement
(or silently steal provenance) under rule 3.

**5. Fiscal year is derived, not copied from SEC's `fy` field.** SEC's `fy`
means "fiscal year of the *filing*," not of the fact's own period -- a 2023
value re-reported as a comparative in a 2026-filed 10-K carries `fy=2025`
in SEC's raw data. `NormalizedFact.fiscal_year` is instead the calendar
year of the fact's own `end` date (valid because MELI's fiscal year is the
calendar year). The raw SEC `fy`/`fp` are preserved as `filing_fiscal_year`
/ `filing_fiscal_period` for provenance only -- don't use them to identify
what period a record covers.

**6. Balance-sheet date classification is form-independent.** A December 31
balance is a fiscal-year-end regardless of whether the *value ultimately
used* came from the 10-K itself or from a later 10-Q's comparative column
(the same number is commonly re-reported there). Classification checks
whether the date was *ever* reported via a 10-K across all its duplicate
occurrences, not just which filing the dedupe rule picked for the value.

## Result: all 13 requested metrics retrieved for MELI

| Metric | Concept(s) actually used | Notes |
|---|---|---|
| Revenue | `Revenues`, `RevenueFromContractWithCustomerExcludingAssessedTax` | tag switched ~2018 (ASC 606) |
| Gross Profit | `GrossProfit` | |
| Operating Income | `OperatingIncomeLoss` | |
| Net Income | `NetIncomeLoss`, `ProfitLoss` | |
| Diluted EPS | `EarningsPerShareDiluted` | |
| Total Assets | `Assets` | |
| Total Liabilities | `Liabilities` | |
| Shareholders' Equity | `StockholdersEquity` | |
| Cash & Cash Equivalents | `CashAndCashEquivalentsAtCarryingValue` | |
| Current Assets | `AssetsCurrent` | |
| Current Liabilities | `LiabilitiesCurrent` | |
| Cash Flow from Operations | `NetCashProvidedByUsedInOperatingActivities` (+ `...ContinuingOperations` for some periods) | quarterly (`Q`) only available for Q1 each year; Q2/Q3 are YTD-only in SEC data, by GAAP convention |
| Capital Expenditures | `PaymentsToAcquireProductiveAssets`, `PaymentsToAcquirePropertyPlantAndEquipment` | tag varies by filing |

No metric was missing for MELI. No duration periods were dropped as
unclassifiable. Full per-period detail, with the exact concept, form,
filing date, and accession number behind every value, is in
`data/normalized/MELI_normalized.json` / `.csv`. Run
`python3 run_meli_ingestion.py` to see the full per-metric report.

## Out of scope (by design, per this milestone)

- No financial ratios or derived metrics -- only the 13 raw line items.
- No frontend.
- No database -- output is flat JSON/CSV files.
- No other tickers -- this proves the approach on one filer before
  generalizing the concept map to companies with different tagging habits.
