"""Milestone 08: the Valuation dimension -- P/E, Price-to-Book, and FCF
Yield, computed by pairing SEC fundamentals with market price history.

Deliberately a separate module from calculations.py, not an extension of
it: that module's docstring is explicit that it performs no I/O and
depends on nothing but SEC XBRL data, consumed as `NormalizedFact`s.
Valuation depends on a second, unrelated data source (market prices from
src/market_data.py), so it gets its own module rather than compromising
calculations.py's contract.

Time alignment (the hard part -- see the Milestone 08 design discussion):
a fundamentals period is paired with the market's closing price on the
first available close ON OR AFTER that period's SEC FILING date, not the
period's own `end` date (see src/market_data.py: this is a weekly close,
not daily -- Alpha Vantage's free tier doesn't support full daily history).
Pairing period-end price with fundamentals not yet public on that date
would be look-ahead bias -- the market didn't know a quarter's EPS on the
day the quarter ended, only once the 10-Q/10-K was filed, often 30-90 days
later. Milestone 15.12 refines "filing date" to the date every input FIRST
became public, and refuses prices too far from the period to stand for it --
see src/price_vintage.py.

P/E and FCF Yield need a TRAILING TWELVE MONTH (TTM) figure for their
quarterly track: a single quarter's EPS or FCF isn't annualized, and
dividing an annualized price multiple by an unannualized quarterly figure
would produce a distorted number. The FY track doesn't need this -- a
fiscal year's own EPS/FCF is already annual.

Guards, matching calculations.py's "never compute a nonsensical number"
principle:
  - P/E is skipped when TTM EPS <= 0 -- a negative P/E isn't "cheap," it's
    undefined, the same sign-flip category as compute_yoy_growth's
    negative-prior-year guard.
  - Price-to-Book is skipped when book equity <= 0 -- mirrors Milestone
    07's leverage-ratio distress reasoning: negative equity makes a
    price-to-book ratio meaningless, not just small.
  - FCF Yield has NO sign guard on FCF itself -- unlike P/E, a negative FCF
    Yield is a perfectly interpretable number (more negative = burning
    more cash relative to market cap); only a zero-or-negative market cap
    (which shouldn't happen with a positive price and positive share
    count, but is guarded defensively) is skipped.

Market Cap = price x diluted_shares_outstanding, using SEC's own
weighted-average diluted share count (the same denominator filers use for
their own reported diluted_eps) rather than a live/current share count
applied uniformly across history -- a company's share count changes via
buybacks, dilution, and splits, so using today's count for a 2015 filing
would silently misstate that period's market cap.

All three metrics' output CalculatedMetric.period_type is plain "FY"/"Q",
never "instant-FY"/"instant-Q" -- even though Price-to-Book is built from
an instant balance-sheet fact (shareholders_equity). A valuation multiple
isn't itself an instant-vs-duration fact the way its inputs are;
normalizing here keeps context.py's valuation rules simple, with no
translation needed the way Milestone 07's current_ratio/leverage_ratio
rules required (see context.py's _INSTANT_PERIOD_TYPE).
"""

from __future__ import annotations

from collections import defaultdict

from .calculations import SkipReason
from .market_data import MarketPrice
from .price_vintage import STALE_PRICE_VINTAGE, PriceVintage, select_price
from .basis import (
    RESTATEMENT_UNEXPLAINED,
    UNCONFIRMED_SPLIT_SIZED_EPS_RESTATEMENT,
    BasisEvent,
    basis_adjustment,
    classify_restatement,
    detect_basis_events,
    spans_event,
    unconfirmed_split_sized_restatement,
)
from .share_integrity import share_integrity_gaps
from .ttm import (
    AMBIGUOUS_WINDOW,
    ChainSet,
    Period,
    anchor_ends,
    chain_index,
    contiguous_chains,
    evaluate_windows,
)
from .models import (
    RESTATED_VALUE_PRE_RESTATEMENT_PRICE,
    RESTATEMENT_BASIS_UNDETERMINED,
    CalculatedMetric,
    CalculationInput,
    NormalizedFact,
)

_TTM_QUARTERS = 4


def _price_input(price: MarketPrice) -> CalculationInput:
    """A market price observation, represented as a CalculationInput so
    CalculatedMetric.inputs stays a single, homogeneous shape -- no new
    dataclass needed. revision_type "none" since market prices, unlike SEC
    filings, have no restatement concept."""
    return CalculationInput(
        metric="market_price",
        period_type="weekly",
        fiscal_year=int(price.date[:4]),
        end=price.date,
        value=price.close,
        revision_type="none",
    )


def _fact_input(fact: NormalizedFact) -> CalculationInput:
    return CalculationInput(
        metric=fact.metric,
        period_type=fact.period_type,
        fiscal_year=fact.fiscal_year,
        end=fact.end,
        value=fact.value,
        revision_type=fact.revision_type,
        derived=fact.derivation is not None,
    )


def _period_label(fiscal_year: int, period_type: str, end: str) -> str:
    return f"FY{fiscal_year}" if period_type == "FY" else f"Q {end}"


def _price_skip(metric: str, label: str, period_type: str, vintage: PriceVintage) -> SkipReason | None:
    """Milestone 15.12. The EvidenceGap for a period with no usable price,
    or None when `vintage.price` may be used. Every valuation metric goes
    through here, so all three share one price-vintage rule."""
    if vintage.price is None:
        return SkipReason(
            metric=metric, period_label=label,
            reason=f"no cached market price on or after the filing date ({vintage.anchor})",
            reason_code="source_data_missing", period_type=period_type, end=vintage.period_end,
            source_system="market_data", missing_input="market_price",
        )
    if vintage.stale:
        return SkipReason(
            metric=metric, period_label=label,
            reason=vintage.stale_detail(),
            reason_code="invalid_metric_condition", period_type=period_type, end=vintage.period_end,
            condition=STALE_PRICE_VINTAGE, observed_value=float(vintage.lag_days),
            missing_input="market_price",
        )
    return None


def _provenance_flags(
    source_facts: tuple[NormalizedFact, ...],
    price_date: str,
    basis_events: list[BasisEvent],
) -> tuple[str, ...]:
    """Milestone 16.1. Named limitations of this output's provenance.

    One flag today: a MATERIALLY RESTATED value paired with a price that
    predates the restating filing. src/price_vintage.py records this as the
    one residual in its rule that does not fail safe -- the price is
    correctly anchored to when the figures were FIRST public, but the value
    used is the one a later filing reported, and on the price's date that
    number did not exist.

    Detected HERE, where the NormalizedFact is in scope, rather than left to
    a consumer. `CalculationInput` carries `revision_type` but not `filed`,
    so a consumer would have to re-join against normalized.json to find
    this out -- which means it would not be found out.

    This flags; it does not fix. The value, the price and the arithmetic are
    all unchanged, and `basis.unconfirmed_split_sized_restatement` still
    gaps the unconfirmable split-sized subset before this is ever reached.

    WHAT IS DELIBERATELY NOT FLAGGED, AND HOW THAT IS ESTABLISHED. A
    restatement that a confirmed corporate action explains is not a
    provenance limitation: a split re-denominates a figure without changing
    what it means. Deciding which restatements those are is
    `basis.classify_restatement`'s job, and Milestone 16.2 moved it there
    after the previous test -- "did basis_adjustment return something?" --
    was found to answer a different question, excusing 20 restatements that
    no action explains and condemning 104 that one does. See that function.
    """
    flags: set[str] = set()
    for fact in source_facts:
        verdict = classify_restatement(fact, basis_events, price_date)
        if not verdict.needs_disclosure:
            continue
        flags.add(
            RESTATED_VALUE_PRE_RESTATEMENT_PRICE
            if verdict.classification == RESTATEMENT_UNEXPLAINED
            else RESTATEMENT_BASIS_UNDETERMINED
        )
    return tuple(sorted(flags))


def _shares_index(facts_by_metric: dict[str, list[NormalizedFact]]) -> dict[tuple[int, str], NormalizedFact]:
    """(fiscal_year, fiscal_period) -> diluted_shares_outstanding fact.

    Matched by fiscal_period label rather than exact `end` date, reusing
    the same trustworthy-label infrastructure Step 1 built for YoY
    matching: diluted_shares_outstanding (a duration/weighted-average fact)
    and the instant balance-sheet fact it gets paired with for
    Price-to-Book don't necessarily share an exact `end` date, but do share
    the same (fiscal_year, fiscal_period) when both labels are trustworthy.
    A fact whose own fiscal_period is None (unreliable, see normalize.py
    rule 5) is excluded -- never matched on a guess."""
    index: dict[tuple[int, str], NormalizedFact] = {}
    for f in facts_by_metric.get("diluted_shares_outstanding", []):
        if f.fiscal_period is None:
            continue
        index[(f.fiscal_year, f.fiscal_period)] = f
    return index


def _pe_outcome(
    end: str, fiscal_year: int, period_type: str,
    source_facts: tuple[NormalizedFact, ...],
    prices: list[MarketPrice],
    basis_events: list[BasisEvent],
) -> CalculatedMetric | SkipReason:
    """What this one window of EPS facts produces: a P/E, or the reason it
    produces none.

    PURE, AND THAT IS THE POINT (Milestone 16.2). It used to append straight
    onto the results and skipped lists, which made it impossible to ask the
    question the duplicate-P/E defect requires asking: do two candidate
    windows for the same period agree? A caller can now compute every
    candidate's outcome and compare them before anything is published.
    """
    label = _period_label(fiscal_year, period_type, end)
    eps_value = sum(f.value for f in source_facts)
    if eps_value <= 0:
        return SkipReason(
            metric="pe_ratio", period_label=label, end=end,
            reason=f"TTM diluted EPS is {'zero' if eps_value == 0 else 'negative'} ({eps_value:.2f}); P/E undefined",
            reason_code="invalid_metric_condition", period_type=period_type,
            condition="non_positive_ttm_eps", observed_value=eps_value,
        )
    vintage = select_price(prices, end, source_facts)
    gap = _price_skip("pe_ratio", label, period_type, vintage)
    if gap is not None:
        return gap
    price = vintage.price

    # Milestone 15.12.1. Every EPS in the window must be on the share basis
    # of THIS price. A split-restated EPS against a pre-split price read
    # NVDA's P/E as 537 instead of 84. See src/basis.py.
    comparable_eps = 0.0
    for fact in source_facts:
        ratio = unconfirmed_split_sized_restatement(fact, basis_events, price.date)
        if ratio is not None:
            return SkipReason(
                metric="pe_ratio", period_label=label, end=end,
                reason=f"diluted EPS for the period ending {fact.end} was restated by a factor of "
                       f"{ratio:.2f} ({fact.original_value:g} filed {fact.original_filed}, "
                       f"{fact.value:g} filed {fact.filed}), the size of a stock split, but no "
                       f"split is confirmed; the price ({price.date}) predates the restatement, so "
                       f"the two may be on different share bases and cannot be combined",
                reason_code="invalid_metric_condition", period_type=period_type,
                condition=UNCONFIRMED_SPLIT_SIZED_EPS_RESTATEMENT, observed_value=ratio,
                missing_input="diluted_eps",
            )
        adjustment = basis_adjustment(fact, basis_events, price.date)
        comparable_eps += adjustment.comparable_value if adjustment else fact.value
    if comparable_eps <= 0:
        return SkipReason(
            metric="pe_ratio", period_label=label, end=end,
            reason=f"TTM diluted EPS on the price's share basis is not positive ({comparable_eps:.2f}); P/E undefined",
            reason_code="invalid_metric_condition", period_type=period_type,
            condition="non_positive_ttm_eps", observed_value=comparable_eps,
        )

    return CalculatedMetric(
        metric="pe_ratio", label="P/E", period_type=period_type,
        fiscal_year=fiscal_year, end=end, value=price.close / comparable_eps, unit="ratio",
        inputs=tuple(_fact_input(f) for f in source_facts) + (_price_input(price),),
        provenance_flags=_provenance_flags(source_facts, price.date, basis_events),
    )


def _published_identity(metric: CalculatedMetric) -> tuple:
    """Everything about a CalculatedMetric that a reader would ever see.

    Two candidate windows are the same answer when these match. `start` is
    absent on purpose and is the whole reason this comparison is by identity
    rather than by object: a quarter re-tagged with a start three days
    earlier reaches the output through nothing but `inputs`, which carries no
    start, so the two windows publish the same figure from the same evidence.
    `value` and `inputs` cover the arithmetic and the price; the price itself
    can still differ between two chains, because `select_price` reads filing
    dates that `inputs` does not carry -- so it is compared through the
    market_price input, which records the date chosen."""
    return (
        metric.value, metric.fiscal_year, metric.unit,
        metric.inputs, metric.provenance_flags,
    )


def _resolve_pe(
    anchor_end: str, period_type: str, fiscal_year: int, chains: ChainSet,
    prices: list[MarketPrice], basis_events: list[BasisEvent],
) -> CalculatedMetric | SkipReason:
    """One answer for one period end, or one reason there is none.

    Milestone 16.2. This function exists so that `compute_pe_ratio` CANNOT
    publish two values for one period: it is handed every candidate window
    for a period end and returns a single outcome.

    The engine previously published 8 such pairs, among them SBUX's quarter
    ending 2009-06-28 as both 81.71 and 36.60 -- one window skipping a
    quarter, the other counting the anchor quarter twice. Neither was right,
    and nothing on disk said which to believe.

    WHEN CANDIDATES DISAGREE, THIS ABSTAINS. It does not take the first, the
    last, the newest filing or the narrowest span. A disagreement means the
    filings do not determine one trailing-twelve-month figure for this
    period, and publishing either number would assert something the evidence
    does not support. Agreement is tested on the published figure itself --
    see `_published_identity` -- so the common case of one quarter re-tagged
    with a different start date resolves to a single answer rather than
    abstaining.
    """
    if not chains.chains:
        return SkipReason(
            metric="pe_ratio",
            period_label=_period_label(fiscal_year, period_type, anchor_end),
            end=anchor_end, reason=chains.detail,
            reason_code="insufficient_history", period_type=period_type,
            condition=chains.condition,
        )

    outcomes = [
        _pe_outcome(
            anchor_end, chain[-1].payload.fiscal_year, period_type,
            tuple(p.payload for p in chain), prices, basis_events,
        )
        for chain in chains.chains
    ]
    computed = [o for o in outcomes if isinstance(o, CalculatedMetric)]

    if not computed:
        # Every candidate was refused. They are in a deterministic order, so
        # the recorded reason is reproducible; where candidates were refused
        # for different reasons, only the first is recorded, which is a loss
        # of detail about a period that publishes nothing either way.
        return outcomes[0]

    distinct = {_published_identity(m) for m in computed}
    if len(distinct) == 1 and len(computed) == len(outcomes):
        return computed[0]

    if len(computed) != len(outcomes):
        detail = (
            f"{len(computed)} of {len(outcomes)} runs of four consecutive quarters "
            f"ending {anchor_end} produce a P/E and the rest are refused, so the "
            f"filings do not establish whether this period has one"
        )
    else:
        values = sorted(round(m.value, 4) for m in computed)
        detail = (
            f"{len(computed)} different runs of four consecutive quarters end "
            f"{anchor_end} and they disagree ({', '.join(f'{v:g}' for v in values)}); "
            f"no one trailing-twelve-month P/E is established for this period"
        )
    return SkipReason(
        metric="pe_ratio",
        period_label=_period_label(fiscal_year, period_type, anchor_end),
        end=anchor_end, reason=detail, reason_code="invalid_metric_condition",
        period_type=period_type, condition=AMBIGUOUS_WINDOW,
    )


def compute_pe_ratio(
    facts_by_metric: dict[str, list[NormalizedFact]],
    prices: list[MarketPrice],
    basis_events: list[BasisEvent] | None = None,
) -> tuple[list[CalculatedMetric], list[SkipReason]]:
    """P/E = price / TTM diluted EPS. FY track uses that fiscal year's own
    (already annual) diluted EPS directly; Q track sums the trailing 4
    quarters' diluted EPS first.

    Milestone 16.2. Both tracks are now driven by DISTINCT PERIOD ENDS, with
    candidate windows formed by following `ttm.contiguous_chains` rather than
    by position in a sorted list, and resolved to a single outcome per end by
    `_resolve_pe`. Three consequences, all of them the point:

      - at most one output per period end, structurally, not by convention;
      - a window of four quarters is four CONSECUTIVE quarters, the rule
        M15.11 already applied to FCF Yield and this metric did not;
      - a quarter that SEC filings tag twice no longer blocks the window that
        is genuinely contiguous -- MELI's quarter ending 2012-09-30 has one,
        and positional candidate formation could not see it.

    The annual track runs through the same machinery with a window of ONE
    period, which is what a fiscal year's own EPS is. It gains nothing from
    contiguity -- a single period is trivially contiguous -- but it gains the
    one-output-per-end guarantee, which it also lacked.
    """
    results: list[CalculatedMetric] = []
    skipped: list[SkipReason] = []
    basis_events = basis_events or []

    for period_type, window in (("FY", 1), ("Q", _TTM_QUARTERS)):
        facts = [
            f for f in facts_by_metric.get("diluted_eps", [])
            if f.period_type == period_type
        ]
        periods = [Period(start=f.start, end=f.end, payload=f) for f in facts]
        index = chain_index(periods)
        for end in anchor_ends(periods):
            # The anchors for one end can disagree about the fiscal year only
            # if SEC tagged the same period into two years; the earliest is
            # used for the label, and `_published_identity` compares
            # fiscal_year, so a real disagreement abstains rather than
            # picking one.
            fiscal_year = min(p.payload.fiscal_year for p in index[end])
            outcome = _resolve_pe(
                end, period_type, fiscal_year,
                contiguous_chains(index, end, window), prices, basis_events,
            )
            if isinstance(outcome, CalculatedMetric):
                results.append(outcome)
            else:
                skipped.append(outcome)

    return results, skipped


def compute_price_to_book(
    facts_by_metric: dict[str, list[NormalizedFact]],
    prices: list[MarketPrice],
    basis_events: list[BasisEvent] | None = None,
) -> tuple[list[CalculatedMetric], list[SkipReason]]:
    """Price-to-Book = Market Cap / Shareholders' Equity, where
    Market Cap = price x diluted shares outstanding (matched to the equity
    fact's own fiscal year/period -- see _shares_index)."""
    results: list[CalculatedMetric] = []
    skipped: list[SkipReason] = []
    shares_index = _shares_index(facts_by_metric)
    integrity_gaps = share_integrity_gaps(facts_by_metric)
    basis_events = basis_events or []

    equity_facts = sorted(
        (f for f in facts_by_metric.get("shareholders_equity", []) if f.period_type in ("instant-FY", "instant-Q")),
        key=lambda f: f.end,
    )
    for equity in equity_facts:
        period_type = "FY" if equity.period_type == "instant-FY" else "Q"
        label = _period_label(equity.fiscal_year, period_type, equity.end)

        if equity.value <= 0:
            skipped.append(SkipReason(
                metric="price_to_book", period_label=label, end=equity.end,
                reason=f"shareholders' equity is {'zero' if equity.value == 0 else 'negative'} "
                       f"({equity.value:,.0f}); price-to-book undefined",
                reason_code="invalid_metric_condition", period_type=period_type,
                condition="non_positive_equity", observed_value=equity.value,
            ))
            continue
        if equity.fiscal_period is None:
            skipped.append(SkipReason(
                metric="price_to_book", period_label=label, end=equity.end,
                reason="fiscal period label unavailable for this period; cannot reliably match diluted shares outstanding",
                reason_code="missing_dependency", period_type=period_type,
                missing_input="trustworthy_fiscal_period_label",
            ))
            continue
        shares = shares_index.get((equity.fiscal_year, equity.fiscal_period))
        if shares is None:
            skipped.append(SkipReason(
                metric="price_to_book", period_label=label, end=equity.end,
                reason="no matching diluted_shares_outstanding for this period",
                reason_code="missing_dependency", period_type=period_type,
                missing_input="diluted_shares_outstanding",
            ))
            continue
        # Milestone 15.9. A share count on a suspect scale, or on a
        # different split basis than the periods around it, cannot be
        # multiplied by a market price -- the product is not this company's
        # market capitalisation. AAPL FY2012 published a P/B of 32.29
        # against neighbouring quarters near 4.7 for exactly this reason.
        # The fact is untouched; only this calculation is withheld.
        flaw = integrity_gaps.get((shares.period_type, shares.end))
        if flaw is not None:
            condition, detail = flaw
            skipped.append(SkipReason(
                metric="price_to_book", period_label=label, end=equity.end,
                reason=detail, reason_code="invalid_metric_condition",
                period_type=period_type, condition=condition,
                observed_value=shares.value, missing_input="diluted_shares_outstanding",
            ))
            continue
        # Milestone 15.10. A weighted-average share count for a period that
        # CONTAINS a corporate action already incorporates it, so there is no
        # single as-traded basis to put it on. Refuse rather than produce a
        # tidy number with no meaning.
        spanned = spans_event(shares, basis_events)
        if spanned is not None:
            skipped.append(SkipReason(
                metric="price_to_book", period_label=label, end=equity.end,
                reason=f"this period contains the {spanned.ratio:g}:1 corporate action of "
                       f"{spanned.date}, so its weighted-average share count has no single "
                       f"basis comparable to a market price",
                reason_code="invalid_metric_condition", period_type=period_type,
                condition="share_basis_spans_corporate_action",
                observed_value=shares.value, missing_input="diluted_shares_outstanding",
            ))
            continue
        vintage = select_price(prices, equity.end, (equity, shares))
        gap = _price_skip("price_to_book", label, period_type, vintage)
        if gap is not None:
            skipped.append(gap)
            continue
        price = vintage.price
        # Milestone 15.12.1: onto the basis of the price just selected, not
        # of the period end.
        adjustment = basis_adjustment(shares, basis_events, price.date)
        share_count = adjustment.comparable_value if adjustment else shares.value

        market_cap = price.close * share_count
        results.append(CalculatedMetric(
            metric="price_to_book", label="Precio/valor libro", period_type=period_type,
            fiscal_year=equity.fiscal_year, end=equity.end, value=market_cap / equity.value, unit="ratio",
            inputs=(_fact_input(equity), _fact_input(shares), _price_input(price)),
            provenance_flags=_provenance_flags((equity, shares), price.date, basis_events),
        ))

    return results, skipped


def _emit_fcf_yield(
    end: str, fiscal_year: int, period_type: str, fcf_value: float,
    cfo_index: dict[tuple[str, str], NormalizedFact],
    shares_index: dict[tuple[int, str], NormalizedFact],
    prices: list[MarketPrice],
    results: list[CalculatedMetric], skipped: list[SkipReason],
    integrity_gaps: dict[tuple[str, str], tuple[str, str]],
    basis_events: list[BasisEvent],
    capex_index: dict[tuple[str, str | None, str], NormalizedFact],
    window_ends: tuple[str, ...] | None = None,
) -> None:
    label = _period_label(fiscal_year, period_type, end)
    cfo = cfo_index.get((period_type, end))
    if cfo is None:
        skipped.append(SkipReason(
            metric="fcf_yield", period_label=label, end=end,
            reason="no matching cash_flow_from_operations fact for this period (needed for filing date)",
            reason_code="missing_dependency", period_type=period_type,
            missing_input="cash_flow_from_operations",
        ))
        return
    if cfo.fiscal_period is None:
        skipped.append(SkipReason(
            metric="fcf_yield", period_label=label, end=end,
            reason="fiscal period label unavailable for this period; cannot reliably match diluted shares outstanding",
            reason_code="missing_dependency", period_type=period_type,
            missing_input="trustworthy_fiscal_period_label",
        ))
        return
    shares = shares_index.get((cfo.fiscal_year, cfo.fiscal_period))
    if shares is None:
        skipped.append(SkipReason(
            metric="fcf_yield", period_label=label, end=end,
            reason="no matching diluted_shares_outstanding for this period",
            reason_code="missing_dependency", period_type=period_type,
            missing_input="diluted_shares_outstanding",
        ))
        return
    # Milestone 15.9 -- same guard as price_to_book: market cap is only
    # meaningful when the share count and the price share a basis and a
    # scale. KO Q1 2017 published an FCF yield of 29,452 (2,945,264%)
    # because its share count was tagged in millions.
    flaw = integrity_gaps.get((shares.period_type, shares.end))
    if flaw is not None:
        condition, detail = flaw
        skipped.append(SkipReason(
            metric="fcf_yield", period_label=label, end=end,
            reason=detail, reason_code="invalid_metric_condition",
            period_type=period_type, condition=condition,
            observed_value=shares.value, missing_input="diluted_shares_outstanding",
        ))
        return
    spanned = spans_event(shares, basis_events)
    if spanned is not None:
        skipped.append(SkipReason(
            metric="fcf_yield", period_label=label, end=end,
            reason=f"this period contains the {spanned.ratio:g}:1 corporate action of "
                   f"{spanned.date}, so its weighted-average share count has no single "
                   f"basis comparable to a market price",
            reason_code="invalid_metric_condition", period_type=period_type,
            condition="share_basis_spans_corporate_action",
            observed_value=shares.value, missing_input="diluted_shares_outstanding",
        ))
        return
    # Milestone 15.12. The price may not precede ANY figure the yield is
    # built from: every quarter's CFO and CapEx in the window, and the share
    # count. The window was already validated as bounded, so each end has
    # its CFO; a CapEx lookup that misses is simply not an input.
    flows: list[NormalizedFact] = []
    for window_end in window_ends or (end,):
        flow_cfo = cfo_index.get((period_type, window_end))
        if flow_cfo is None:
            continue
        flows.append(flow_cfo)
        capex = capex_index.get((period_type, flow_cfo.start, window_end))
        if capex is not None:
            flows.append(capex)
    vintage = select_price(prices, end, (*flows, shares))
    gap = _price_skip("fcf_yield", label, period_type, vintage)
    if gap is not None:
        skipped.append(gap)
        return
    price = vintage.price
    adjustment = basis_adjustment(shares, basis_events, price.date)  # M15.12.1
    share_count = adjustment.comparable_value if adjustment else shares.value

    market_cap = price.close * share_count
    if market_cap <= 0:
        skipped.append(SkipReason(
            metric="fcf_yield", period_label=label, end=end,
            reason="market cap is zero or negative; FCF yield undefined",
            reason_code="invalid_metric_condition", period_type=period_type,
            condition="non_positive_market_cap", observed_value=market_cap,
        ))
        return

    results.append(CalculatedMetric(
        metric="fcf_yield", label="Rendimiento de FCF", period_type=period_type,
        fiscal_year=fiscal_year, end=end, value=fcf_value / market_cap, unit="ratio",
        inputs=(_fact_input(cfo), _fact_input(shares), _price_input(price)),
        provenance_flags=_provenance_flags((cfo, shares), price.date, basis_events),
    ))


def compute_fcf_yield(
    facts_by_metric: dict[str, list[NormalizedFact]],
    calculated_by_metric: dict[str, list[CalculatedMetric]],
    prices: list[MarketPrice],
    basis_events: list[BasisEvent] | None = None,
) -> tuple[list[CalculatedMetric], list[SkipReason]]:
    """FCF Yield = TTM Free Cash Flow / Market Cap. FY track uses that
    fiscal year's own FCF directly; Q track sums the trailing 4 quarters.
    Filing date and fiscal_period (for market-price alignment and
    shares-outstanding matching) are read from cash_flow_from_operations --
    one of free_cash_flow's own inputs, reported in the same filing --
    since CalculatedMetric itself doesn't carry a `filed` field."""
    results: list[CalculatedMetric] = []
    skipped: list[SkipReason] = []
    shares_index = _shares_index(facts_by_metric)
    integrity_gaps = share_integrity_gaps(facts_by_metric)
    basis_events = basis_events or []
    cfo_index = {(f.period_type, f.end): f for f in facts_by_metric.get("cash_flow_from_operations", [])}
    capex_index = {
        (f.period_type, f.start, f.end): f for f in facts_by_metric.get("capital_expenditures", [])
    }

    fy_fcf = sorted(
        (f for f in calculated_by_metric.get("free_cash_flow", []) if f.period_type == "FY"),
        key=lambda f: f.end,
    )
    for f in fy_fcf:
        _emit_fcf_yield(f.end, f.fiscal_year, "FY", f.value, cfo_index, shares_index,
                        prices, results, skipped, integrity_gaps, basis_events, capex_index)

    # Milestone 15.11B. The quarterly track sums four quarters and calls the
    # result "trailing twelve months", but previously took them BY POSITION
    # with no check that they were consecutive -- 173 of 834 windows were
    # not, and the worst spanned years.
    #
    # PAYLOAD CONVENTION, documented here rather than in ttm.py, which must
    # not know what a free cash flow is: a Period's bounds come from the
    # `cash_flow_from_operations` fact for that quarter, because
    # CalculatedMetric carries no `start` of its own, and its payload is the
    # free_cash_flow CalculatedMetric whose value the window sums. A quarter
    # whose CFO fact is missing gets `start=None`, which ttm.py rejects as
    # unbounded rather than guessing at consecutiveness.
    q_fcf = sorted(
        (f for f in calculated_by_metric.get("free_cash_flow", []) if f.period_type == "Q"),
        key=lambda f: f.end,
    )
    periods = []
    for fcf in q_fcf:
        source = cfo_index.get(("Q", fcf.end))
        periods.append(Period(start=source.start if source else None, end=fcf.end, payload=fcf))

    for window in evaluate_windows(periods):
        anchor = window.periods[-1].payload
        if not window.valid:
            skipped.append(SkipReason(
                metric="fcf_yield",
                period_label=_period_label(anchor.fiscal_year, "Q", anchor.end),
                end=anchor.end,
                reason=window.detail,
                reason_code="invalid_metric_condition", period_type="Q",
                condition=window.condition,
            ))
            continue
        ttm_fcf = sum(p.payload.value for p in window.periods)
        _emit_fcf_yield(anchor.end, anchor.fiscal_year, "Q", ttm_fcf, cfo_index, shares_index,
                        prices, results, skipped, integrity_gaps, basis_events, capex_index,
                        window_ends=tuple(p.end for p in window.periods))

    return results, skipped


def calculate_all_valuation_metrics(
    facts_by_metric: dict[str, list[NormalizedFact]],
    calculated_by_metric: dict[str, list[CalculatedMetric]],
    prices: list[MarketPrice],
    company_facts: dict | None = None,
) -> tuple[list[CalculatedMetric], list[SkipReason]]:
    """Run every valuation calculation. Returns (results, skipped).

    `company_facts` is optional so existing callers keep working unchanged;
    without it no corporate-action events are detected and share counts are
    used exactly as SEC reported them (the pre-M15.10 behaviour)."""
    results: list[CalculatedMetric] = []
    skipped: list[SkipReason] = []
    events = detect_basis_events(company_facts, prices) if company_facts else []

    for fn_results, fn_skipped in (
        compute_pe_ratio(facts_by_metric, prices, events),
        compute_price_to_book(facts_by_metric, prices, events),
        compute_fcf_yield(facts_by_metric, calculated_by_metric, prices, events),
    ):
        results.extend(fn_results)
        skipped.extend(fn_skipped)

    return withdraw_contested_periods(results, skipped)


def withdraw_contested_periods(
    results: list[CalculatedMetric], skipped: list[SkipReason],
) -> tuple[list[CalculatedMetric], list[SkipReason]]:
    """Milestone 16.2. One value per (metric, period_type, end), or none.

    `compute_pe_ratio` already guarantees this for itself by construction.
    This is the stage-wide net: Price-to-Book and FCF Yield each walk a list
    of facts and emit per fact, so neither is structurally prevented from
    emitting twice for one period end if SEC ever tags one twice -- measured
    over the current universe neither does, which makes this a no-op today
    and a guard rather than a fix.

    A contested period is WITHDRAWN, both values, not resolved. Picking one
    of two disagreeing figures is the thing that published SBUX's quarter
    ending 2009-06-28 as both 81.71 and 36.60; a reader who sees one number
    has no way to know another existed. Identical duplicates collapse
    silently -- there is nothing contested about the same figure twice.
    """
    by_key: dict[tuple[str, str, str], list[CalculatedMetric]] = defaultdict(list)
    for metric in results:
        by_key[(metric.metric, metric.period_type, metric.end)].append(metric)

    kept: list[CalculatedMetric] = []
    withdrawn = list(skipped)
    for (name, period_type, end), group in by_key.items():
        if len({_published_identity(m) for m in group}) == 1:
            kept.append(group[0])
            continue
        values = sorted(round(m.value, 4) for m in group)
        withdrawn.append(SkipReason(
            metric=name,
            period_label=_period_label(group[0].fiscal_year, period_type, end),
            end=end,
            reason=f"{len(group)} different values were computed for this period "
                   f"({', '.join(f'{v:g}' for v in values)}); both are withheld "
                   f"because nothing establishes which is this period's figure",
            reason_code="invalid_metric_condition", period_type=period_type,
            condition=AMBIGUOUS_WINDOW,
        ))

    kept.sort(key=lambda m: (m.metric, m.period_type, m.end))
    return kept, withdrawn
