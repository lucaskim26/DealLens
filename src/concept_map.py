"""Metric -> XBRL concept fallback map.

SEC filers don't all use the same us-gaap tag for the same economic concept,
and a single filer's tag can change over time (the most common cause: ASC 606
revenue recognition adoption around 2018, which moved many filers from
`Revenues` to `RevenueFromContractWithCustomerExcludingAssessedTax`).

Each metric below lists candidate concepts in priority order. Extraction
tries the first candidate; if a given period isn't present under it, it
falls through to the next candidate for that same period. Whichever concept
actually supplies a period's value is recorded on the normalized fact, so
the source is always traceable -- nothing is inferred or blended silently.

`period_type` distinguishes:
  - "instant": balance-sheet items, tagged with only an `end` date.
  - "duration": income-statement / cash-flow items, tagged with `start` and
    `end` dates. These require the annual/quarterly/YTD classification in
    normalize.py because a "duration" fact can be a full year, a discrete
    quarter, or a year-to-date cumulative period.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MetricSpec:
    key: str
    label: str
    statement: str
    period_type: str  # "instant" | "duration"
    unit: str  # expected XBRL unit key, e.g. "USD" or "USD-per-shares"
    concepts: tuple[str, ...]  # ordered fallback list, most-preferred first


METRIC_SPECS: tuple[MetricSpec, ...] = (
    # --- Income statement ---------------------------------------------
    MetricSpec(
        key="revenue",
        label="Revenue",
        statement="income_statement",
        period_type="duration",
        unit="USD",
        concepts=(
            "Revenues",
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "RevenueFromContractWithCustomerIncludingAssessedTax",
            "SalesRevenueNet",
            # MELI reported revenue under this concept 2008-2017, before
            # switching to `Revenues` (2016+) and later ASC 606 tags. Kept
            # last so it only fills periods the newer concepts don't cover,
            # never overrides them where both exist (see README rule 1).
            "SalesRevenueServicesNet",
            # KO (The Coca-Cola Company) reported revenue under this concept
            # 2007-2018, before switching to `Revenues`/ASC 606 tags -- a
            # different element name from `SalesRevenueNet` above (goods vs.
            # net, one word off), which is why it was missing from this list
            # entirely rather than just being deprioritized (VALIDATION_REPORT.md
            # Part 2, KO section: 53 of the expected periods retrieved before
            # this fix). Kept last for the same reason as
            # SalesRevenueServicesNet: only fills gaps, never overrides a
            # higher-priority concept where both exist for the same period.
            "SalesRevenueGoodsNet",
        ),
    ),
    MetricSpec(
        key="gross_profit",
        label="Gross Profit",
        statement="income_statement",
        period_type="duration",
        unit="USD",
        concepts=("GrossProfit",),
    ),
    MetricSpec(
        key="operating_income",
        label="Operating Income",
        statement="income_statement",
        period_type="duration",
        unit="USD",
        concepts=("OperatingIncomeLoss",),
    ),
    MetricSpec(
        key="net_income",
        label="Net Income",
        statement="income_statement",
        period_type="duration",
        unit="USD",
        concepts=("NetIncomeLoss", "ProfitLoss"),
    ),
    MetricSpec(
        key="diluted_eps",
        label="Diluted EPS",
        statement="income_statement",
        period_type="duration",
        unit="USD/shares",
        concepts=("EarningsPerShareDiluted",),
    ),
    MetricSpec(
        key="diluted_shares_outstanding",
        label="Diluted Shares Outstanding",
        statement="income_statement",
        period_type="duration",
        unit="shares",
        # Milestone 08: the same weighted-average share count filers use to
        # compute their own reported diluted_eps -- reused here (rather
        # than a live market-data share count) so Market Cap = price x
        # shares is built from a historically accurate, period-matched
        # share count, not today's count applied uniformly across history.
        concepts=("WeightedAverageNumberOfDilutedSharesOutstanding",),
    ),
    # --- Balance sheet ---------------------------------------------------
    MetricSpec(
        key="total_assets",
        label="Total Assets",
        statement="balance_sheet",
        period_type="instant",
        unit="USD",
        concepts=("Assets",),
    ),
    MetricSpec(
        key="total_liabilities",
        label="Total Liabilities",
        statement="balance_sheet",
        period_type="instant",
        unit="USD",
        concepts=("Liabilities",),
    ),
    MetricSpec(
        key="shareholders_equity",
        label="Shareholders' Equity",
        statement="balance_sheet",
        period_type="instant",
        unit="USD",
        concepts=(
            "StockholdersEquity",
            "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        ),
    ),
    MetricSpec(
        key="cash_and_equivalents",
        label="Cash & Cash Equivalents",
        statement="balance_sheet",
        period_type="instant",
        unit="USD",
        concepts=(
            "CashAndCashEquivalentsAtCarryingValue",
            "CashAndCashEquivalentsAtCarryingValueIncludingDiscontinuedOperations",
        ),
    ),
    MetricSpec(
        key="current_assets",
        label="Current Assets",
        statement="balance_sheet",
        period_type="instant",
        unit="USD",
        concepts=("AssetsCurrent",),
    ),
    MetricSpec(
        key="current_liabilities",
        label="Current Liabilities",
        statement="balance_sheet",
        period_type="instant",
        unit="USD",
        concepts=("LiabilitiesCurrent",),
    ),
    # --- Cash flow -----------------------------------------------------
    MetricSpec(
        key="cash_flow_from_operations",
        label="Cash Flow from Operations",
        statement="cash_flow",
        period_type="duration",
        unit="USD",
        concepts=(
            "NetCashProvidedByUsedInOperatingActivities",
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
        ),
    ),
    MetricSpec(
        key="capital_expenditures",
        label="Capital Expenditures",
        statement="cash_flow",
        period_type="duration",
        unit="USD",
        concepts=(
            "PaymentsToAcquirePropertyPlantAndEquipment",
            "PaymentsToAcquireProductiveAssets",
        ),
    ),
)

METRICS_BY_KEY = {spec.key: spec for spec in METRIC_SPECS}
