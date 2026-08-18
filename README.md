# DealLens -- SEC Data Pipeline & Frontend MVP for MELI (Milestones 01-05)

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
  sec_client.py       SEC EDGAR HTTP client: User-Agent header, raw-response caching
  concept_map.py      metric -> ordered list of candidate XBRL concepts (documented fallback rule)
  normalize.py         period classification, provenance/restatement handling, extraction
  calculations.py      margins, YoY growth, FCF -- derived from NormalizedFacts only
  context.py            rule-based Insight generation -- derived from CalculatedMetrics only
  take.py                deterministic Bull/Bear/Verdict synthesis -- derived from Insights only
  models.py             NormalizedFact, CalculatedMetric, Insight, DealLensTake -- the shapes downstream code consumes
run_meli_ingestion.py     entry point: fetch -> normalize -> save -> report
run_meli_calculations.py  entry point: normalize (cached) -> calculate -> save -> report
run_meli_context.py       entry point: normalize+calculate (cached) -> generate insights -> save -> report
run_meli_take.py           entry point: full pipeline (cached) -> synthesize take -> save -> report
tests/
  test_normalize.py     provenance/restatement rule coverage
  test_calculations.py  period-matching and calculation-guard coverage
  test_context.py        trend-classifier edge cases and rule coverage
  test_take.py            weighted-average scoring and threshold-boundary coverage
data/
  raw/               unmodified SEC companyfacts JSON (source of truth)
  normalized/        MELI_normalized.json and .csv (Milestone 01 output)
  calculated/        MELI_calculated.json and .csv (Milestone 02 output)
  insights/          MELI_insights.json (Milestone 03 output)
  take/              MELI_take.json (Milestone 04 output)
sync_data.py            copies take/insights/calculated JSON into frontend/public/data/
frontend/                Vite + React + TypeScript + Tailwind + Recharts (Milestone 05)
  src/
    types.ts             TypeScript mirror of src/models.py's dataclasses
    data/DealLensDataContext.tsx  fetches public/data/*.json, holds FY|Q period selection
    lib/                 glossary.ts (plain-English definitions), signalStyles.ts, format.ts
    components/           read-only presentational components, no local business logic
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
| Revenue | `SalesRevenueServicesNet`, `Revenues`, `RevenueFromContractWithCustomerExcludingAssessedTax` | tag changed twice: `SalesRevenueServicesNet` (2008-2017) -> `Revenues` (2016+) -> ASC 606 tag (2018+); `SalesRevenueServicesNet` was added after Milestone 02's calculation layer exposed the gap it left (see below) |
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

## Milestone 01 out of scope (by design)

- No frontend.
- No database -- output is flat JSON/CSV files.
- No other tickers -- this proves the approach on one filer before
  generalizing the concept map to companies with different tagging habits.

## Milestone 02: Derived Financial Calculations

`src/calculations.py` consumes `dict[str, list[NormalizedFact]]` (Milestone
01's output) and derives Gross/Operating/Net Income Margin, Revenue YoY
Growth (FY and quarterly), and Free Cash Flow. It performs no I/O and never
touches raw SEC data -- purely a function of the normalized layer, kept in
`data/calculated/` rather than mixed into `data/normalized/`, since these
are an opinionated derived layer, not a faithful transcription.

**Rules:**

1. **Exact period matching.** A margin combines two different metrics (e.g.
   `gross_profit` / `revenue`); they're only paired when they share the
   identical `(period_type, start, end)` -- never "most recent of each,"
   which could silently combine mismatched periods. Free Cash Flow
   (`cash_flow_from_operations - capital_expenditures`) uses the same rule.
   Wherever an exact match isn't available, the period is skipped with an
   explicit reason -- nothing is estimated or interpolated.
2. **YoY growth matches by calendar anniversary, not fiscal-year arithmetic.**
   Revenue YoY growth pairs two facts of the same `period_type` whose `end`
   date's (month, day) match a year apart -- so Q1 only ever compares
   against Q1, never Q2. Guards against zero or negative prior-year values
   (undefined/non-meaningful growth) skip with a reason rather than
   producing an infinite or nonsensical percentage.
3. **Defensive CapEx sign handling.** CapEx's XBRL concepts are defined as a
   positive cash-outflow magnitude, confirmed during the Milestone 01
   audit, so FCF = CFO - CapEx. This is not trusted blindly: `abs(capex)`
   is used so that if a filing ever reports CapEx as negative, FCF still
   subtracts the outflow instead of silently adding it (which would
   inflate FCF); any such sign anomaly is recorded as a warning.

**Validation finding:** the first run against MELI produced 160 skipped
periods, the overwhelming majority "no matching revenue for this exact
period" concentrated in 2008-2015. Investigating confirmed a genuine
Milestone 01 gap, not a calculations bug: MELI tagged revenue under
`SalesRevenueServicesNet` from 2008-2017, a concept that wasn't in
`concept_map.py`'s fallback list. Adding it (see the Revenue row above)
extended normalized revenue from 69 to 122 periods and dropped total
calculation skips from 160 to 9 -- the remaining 9 are genuine boundaries
of the historical data (e.g. FY2008 has no FY2007 to compare against),
each still reported with its reason. This is presented as the intended
outcome of the strict-matching design: a silent fallback would have masked
the gap instead of surfacing it.

Run it:

```
python3 run_meli_calculations.py
```

## Milestone 03: Context Engine (rule-based Insights)

`src/context.py` consumes `dict[str, list[CalculatedMetric]]` (Milestone
02's output) and produces `Insight` records -- short, structured, human-
readable observations about trend direction. No LLM or external API is
involved: it's deterministic rule-based logic, kept in `data/insights/`.

Insights are generated only for the **most recent** FY and the most recent
Q (one "where do things stand right now" story per period type), each
using a **trailing 3-period window** of history as context. If fewer than
3 comparable periods exist, that insight is silently not generated for
that period type -- consistent with never guessing from partial data.

**Design, in three layers** (kept separate so the rules never turn into
nested-if spaghetti):

1. **One shared math helper**, `_classify_direction`, takes a plain list of
   numbers and returns `"increasing" | "decreasing" | "flat" | "mixed"`
   (or `"insufficient_data"`). Reused by all three rules -- growth trend,
   margin trend, and FCF's own value trajectory are all just "is this
   sequence of numbers going up, down, or reversing." A genuine reversal
   (an up move AND a down move within the window) is classified `"mixed"`
   rather than forced into a binary call -- deliberately, so e.g. a
   revenue growth rate of 40% -> 37% -> 39% reads as "mixed," not
   misleadingly "decelerating" (only the most recent move) or
   "accelerating" (only comparing the endpoints).
2. **Copy lookup tables** map a classification (or, for FCF, a
   `(is_healthy, direction)` pair) to `(signal, headline)` -- no
   conditionals, just dict lookups.
3. **A rule registry** (`RULES`), each entry a small function with a
   uniform signature that pulls its trailing window, classifies, looks up
   copy, and builds an `Insight`. Adding a 4th rule later means writing one
   function and appending it to the tuple.

**The three MVP rules:** Revenue Growth Trend (`revenue_yoy_growth`),
Gross Margin Trend (`gross_margin`), and FCF Health (`free_cash_flow`,
combining current-value sign with trailing direction via the lookup
table above -- e.g. "positive but shrinking" vs. "negative but
improving" are different signals, not collapsed into one).

Every `Insight` carries an `evidence` tuple of the exact `CalculatedMetric`
values examined -- same traceability principle as every layer before it.

Run it:

```
python3 run_meli_context.py
```

## Milestone 04: The DealLens Take (deterministic synthesis)

`src/take.py` consumes `list[Insight]` (Milestone 03's output) and
produces a `DealLensTake` per period_type: a Bull Case, a Bear Case,
Neutral Notes, and an overall Verdict. No LLM -- a documented, auditable
weighted average, kept in `data/take/`.

Takes are produced **separately for FY and Q**, never pooled -- a
quarter's near-term momentum shouldn't dilute, or be diluted by, the
annual fundamentals story.

**Scoring:**

1. Each `Insight.topic` has a fixed weight -- `cash_flow_health: 1.5`,
   `revenue_growth: 1.5`, `margin_trend: 1.0` -- per product guidance that
   cash generation and top-line growth matter more than margin trend
   alone. An unrecognized topic defaults to weight 1.0 rather than
   crashing, and the weight actually used is always visible in `basis`.
2. Each `Insight.signal` maps to a fixed score: `positive: +1.0`,
   `warning: -0.5`, `negative: -1.0`, `neutral: 0.0` -- `warning` is a
   softer negative than `negative` (shrinking-but-still-positive isn't as
   bad as negative-and-worsening).
3. `verdict_score` is a **weighted average**, not a weighted sum:
   `sum(weight * score) / sum(weight)`, over only the topics that actually
   produced an Insight for that period. This is what makes the score
   robust to missing insights -- if only one topic is available, the score
   reflects that signal at full strength rather than being diluted toward
   zero by topics that never fired.
4. `verdict_label` reads off two fixed thresholds: `>= 0.4` is "Strong
   Fundamentals," `<= -0.4` is "Weak Fundamentals," otherwise "Mixed
   Fundamentals." These require a fairly clean sweep of positive signals
   to earn "Strong" -- verified against MELI's own data: FY2025 scores
   `+0.25` (strong FCF offset by margin compression and inconclusive
   growth -> Mixed), and the most recent quarter scores `+0.38` (one
   clearly positive signal alone isn't enough to cross into Strong).

**Conflicting signals are surfaced, not resolved into a narrative.** A
"stellar growth, terrible margins" scenario naturally produces both a
populated `bull_case` and `bear_case`, weighted proportionally in the
score -- no synthesized prose explaining the tension, which would drift
back toward the LLM-shaped territory this milestone deliberately avoids.
Showing both sides side by side *is* the honest handling of conflict.

`DealLensTake.neutral_notes` keeps "mixed"/"inconsistent" Insights
visible rather than forcing them into bull or bear -- preserving
Milestone 03's refusal to overclaim.

Run it:

```
python3 run_meli_take.py
```

## Milestone 05: Frontend MVP

`frontend/` is a read-only React + Vite + TypeScript app that renders the
backend's output for a retail-investor audience -- no database, no API
server. It fetches three static JSON files (`take.json`, `insights.json`,
`calculated.json`) from `frontend/public/data/`, copied there by
`sync_data.py` from the backend's `data/take/`, `data/insights/`, and
`data/calculated/` output. Re-run `python3 sync_data.py` after any backend
pipeline run to refresh what the frontend serves.

**Layout follows the product's own Conclusion -> Context -> Data
philosophy**, top to bottom on one page: an Annual/Quarterly toggle, a
Verdict Hero (the headline label and score gauge), Bull Case / Bear Case
cards, Other Observations (neutral signals, kept visible rather than
forced into bull or bear), an expandable "how was this calculated"
trace of `DealLensTake.basis`, per-topic Insight cards with trailing-period
sparklines, and a Metrics Explorer with fuller historical charts and a
data table.

**Plain-English glossary layer.** Retail investors aren't assumed to know
what "gross margin" or "free cash flow" means. `frontend/src/lib/glossary.ts`
maps each calculated metric to an "explain it like I'm 5" definition,
rendered via an expandable `<details>` disclosure ("What does this
mean?") on every Insight card and Metrics Explorer chart, plus hover
tooltips on the metrics table's column headers -- native `<details>` and
`title` rather than a hover-only tooltip library, so it works the same on
touch and desktop.

**Visual design**: a clean, minimalist light theme (soft `slate-50`
background, white cards with `shadow-sm` rather than heavy borders,
generous spacing) aimed at feeling approachable rather than like a dense
trading terminal. Signal colors (positive/negative/warning/neutral) use
600-weight text on pale-50 fills for AA-contrast professionalism without
looking garish.

Run it:

```
python3 sync_data.py
cd frontend && npm install && npm run dev
```

## Milestone 08: Valuation Engine

Answers a different question from every prior milestone: not "are the
fundamentals healthy" but "is the current price reasonable relative to
those fundamentals." This needs a second, unrelated data source --
market prices -- and is deliberately **architecturally separate** from
the Fundamentals `DealLensTake`: `ValuationInsight` (in `src/models.py`)
is a distinct type from `Insight`, produced by a separate rule registry
in `src/context.py`, and never passed to `take.synthesize_take`. That
separation is structural (a type mismatch), not just a convention --
Valuation cannot silently leak into `verdict_score`.

**Market data: Alpha Vantage, weekly closes.** `src/market_data.py`
fetches and caches (`data/market/`) a company's price history via
`fetch_market_data.py`. Requires a free `DEALLENS_ALPHA_VANTAGE_KEY`
environment variable -- never committed. Weekly, not daily: Alpha
Vantage's free tier no longer includes full-history daily data
(`outputsize=full` is premium-only, confirmed live during this
milestone's validation), while `TIME_SERIES_WEEKLY` remains free-tier
with full history. Caching is indefinite -- a closed week's price never
changes, so there's nothing to go stale.

**Filing-date alignment, to prevent look-ahead bias.** A fundamentals
period is paired with the first available price close **on or after
the SEC filing date** (`find_price_on_or_after`), never the period's own
`end` date. The market didn't know a quarter's EPS on the day the
quarter ended -- only once the 10-Q/10-K was actually filed, often
30-90 days later. Pairing period-end price with not-yet-public
fundamentals would silently look into the future.

**Metrics** (`src/valuation.py`), all built only from data the pipeline
already ingests (plus one new concept, `diluted_shares_outstanding`, for
Market Cap):

1. **P/E** = price / TTM diluted EPS. Skipped when TTM EPS <= 0 -- a
   negative P/E isn't "cheap," it's undefined, the same sign-flip
   category as `compute_yoy_growth`'s negative-prior-year guard.
2. **Price-to-Book** = Market Cap / Shareholders' Equity. Skipped when
   equity <= 0, mirroring Milestone 07's leverage-ratio distress
   reasoning.
3. **FCF Yield** = TTM Free Cash Flow / Market Cap. No sign guard --
   unlike P/E, a negative yield is a perfectly meaningful number (burning
   cash relative to market cap).

The quarterly track TTM-sums the trailing 4 quarters (a single quarter's
EPS or FCF isn't annualized); the FY track uses each fiscal year's own
already-annual figure directly.

**Context: relative to the company's own history, never a universal
threshold.** `rule_pe_valuation` / `rule_pb_valuation` /
`rule_fcf_yield_valuation` classify each multiple `high`/`fair`/`low`
against that same company's own trailing median (3 fiscal years, or 12
trailing quarters -- both ~3 years). DealLens deliberately never asserts
"a P/E below 15 is cheap" -- what multiple is "correct" is
company- and industry-specific, and asserting a universal cutoff would be
actual investment advice, which this project explicitly is not.

Run it:

```
export DEALLENS_ALPHA_VANTAGE_KEY=your-free-key
python3 fetch_market_data.py
python3 run_meli_valuation.py
python3 sync_data.py
cd frontend && npm install && npm run dev
```
