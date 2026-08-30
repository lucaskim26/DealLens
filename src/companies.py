"""Minimal ticker -> CIK registry.

Milestone 06 replaces the four run_*.py scripts' duplicated
`MELI_CIK = 1099590` constants with this single lookup. It is deliberately
NOT a general "resolve any ticker" mechanism -- SEC does publish a full
ticker->CIK mapping (https://www.sec.gov/files/company_tickers.json) that
could replace this, but pulling that in is unnecessary machinery for a
handful of companies DealLens has actually been validated against. Add a
line here, with the CIK confirmed against that same SEC file, each time a
new company is tested.
"""

from __future__ import annotations

from .models import CompanyInfo

TICKER_TO_CIK: dict[str, int] = {
    "MELI": 1099590,  # MercadoLibre, Inc. -- Milestones 01-05
    # Milestone 06 validation set (see VALIDATION_REPORT.md):
    "AAPL": 320193,  # Apple Inc. -- non-calendar fiscal year (ends late September)
    "CVNA": 1690820,  # Carvana Co. -- loss-making/high-growth with dramatic swings
    "KO": 21344,  # The Coca-Cola Company -- mature/low-growth

    # Milestone 15.6 universe expansion. Every CIK below was confirmed
    # against https://www.sec.gov/files/company_tickers.json, not recalled.
    # Selection criteria: high trading volume (what a retail user is
    # actually likely to look up), a long filing history, and a generic
    # operating-company structure -- banks, insurers and REITs are
    # deliberately excluded because several rules here (notably
    # current_ratio >= 1.0 as "healthy") encode assumptions that simply
    # don't hold for those balance sheets, and would produce confident
    # wrong readings rather than honest gaps.
    "NVDA": 1045810,  # NVIDIA Corp
    "MU": 723125,  # Micron Technology -- deeply cyclical memory margins; non-calendar FY
    "META": 1326801,  # Meta Platforms
    "AMD": 2488,  # Advanced Micro Devices
    "INTC": 50863,  # Intel Corp -- declining margins + weak FCF + rising leverage
    "TSLA": 1318605,  # Tesla -- revenue growth alongside margin compression
    "BA": 12927,  # Boeing -- negative shareholders' equity (exercises the P/B and leverage>1.0 guards)
    "WBD": 1437107,  # Warner Bros. Discovery -- high leverage with losses
    "SBUX": 829224,  # Starbucks -- negative equity from sustained buybacks
    "T": 732717,  # AT&T -- telecom, structurally high leverage
    "PFE": 78003,  # Pfizer -- sharp post-2022 revenue decline
    "NKE": 320187,  # NIKE -- decelerating consumer growth
}


class UnknownTickerError(ValueError):
    pass


def resolve_cik(ticker: str) -> int:
    """Look up a ticker's CIK. Raises UnknownTickerError (not a silent
    guess) if the ticker hasn't been added to TICKER_TO_CIK."""
    ticker = ticker.upper()
    if ticker not in TICKER_TO_CIK:
        raise UnknownTickerError(
            f"Unknown ticker {ticker!r}. Add it to TICKER_TO_CIK in src/companies.py "
            f"with its SEC CIK -- confirm at https://www.sec.gov/cgi-bin/browse-edgar "
            f"or https://www.sec.gov/files/company_tickers.json before adding it, "
            f"rather than guessing."
        )
    return TICKER_TO_CIK[ticker]


def build_company_info(company_facts: dict, ticker: str, cik: int) -> CompanyInfo:
    """Company identity for a pipeline run, sourced from SEC's own response
    (entityName) plus the ticker/CIK the run was invoked with -- not
    hardcoded anywhere downstream (see Milestone 06)."""
    return CompanyInfo(
        ticker=ticker.upper(),
        name=company_facts.get("entityName", ticker.upper()),
        cik=cik,
    )
