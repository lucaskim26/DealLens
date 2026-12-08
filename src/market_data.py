"""Milestone 08: fetch and cache weekly stock price history from Alpha
Vantage.

Mirrors sec_client.py's role exactly -- a raw fetch-and-cache layer with no
interpretation. `parse_weekly_prices` is the separate, pure-function
normalization step (mirroring normalize.py's relationship to sec_client.py):
it turns Alpha Vantage's raw response shape into the plain `MarketPrice`
list the rest of the pipeline actually consumes.

Weekly, not daily: Alpha Vantage's free tier no longer includes full
history for TIME_SERIES_DAILY (outputsize=full is now a premium-only
parameter -- confirmed live during Milestone 08 validation, a change from
when this data source was originally evaluated). TIME_SERIES_DAILY with
outputsize=compact only covers the most recent ~100 trading days (~5
months), far short of the multi-year history the valuation baseline needs.
TIME_SERIES_WEEKLY remains free-tier and returns full history (MELI:
back to 2007). This is a deliberate, approved adjustment to the original
"daily market prices" design: filing-date alignment (find_price_on_or_after)
now resolves to the nearest WEEKLY close on or after the filing date,
rather than the nearest trading day -- up to ~6 days of added slippage
versus true daily alignment, not a change to the alignment principle
itself (still never look-ahead, still the first available close ON OR
AFTER the filing date). Nothing else in the pipeline (valuation.py,
context.py) needed to change: both only ever see a sorted list of
(date, close) pairs, indifferent to the underlying granularity.

Requires the DEALLENS_ALPHA_VANTAGE_KEY environment variable (a free key
from https://www.alphavantage.co/support/#api-key) -- never hardcoded or
committed. Unlike SEC EDGAR, Alpha Vantage requires an API key; this is the
one new piece of infrastructure Milestone 08 introduces.

Caching is indefinite, not time-boxed: a closed week's closing price never
changes, so there is nothing to go stale the way SEC data can (a company
can restate a filing; a historical close price is final). The raw response
is cached once per ticker and only re-fetched on an explicit --refresh.
"""

from __future__ import annotations

import bisect
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .sec_client import _ssl_context

ALPHA_VANTAGE_URL = "https://www.alphavantage.co/query"
API_KEY_ENV_VAR = "DEALLENS_ALPHA_VANTAGE_KEY"


class MarketDataError(RuntimeError):
    pass


@dataclass(frozen=True)
class MarketPrice:
    date: str  # ISO date
    close: float


def _api_key() -> str:
    key = os.environ.get(API_KEY_ENV_VAR)
    if not key:
        raise MarketDataError(
            f"{API_KEY_ENV_VAR} is not set. Get a free key at "
            f"https://www.alphavantage.co/support/#api-key and set it as an "
            f"environment variable -- never hardcode it in source or commit it."
        )
    return key


def fetch_weekly_prices(ticker: str, raw_cache_path: Path, force_refresh: bool = False) -> dict:
    """Fetch Alpha Vantage's full weekly price history for `ticker`. Returns
    the parsed JSON response as-is (source of truth, untouched) -- same
    contract as sec_client.fetch_company_facts. Cached indefinitely once
    fetched (see module docstring); only re-fetched on `force_refresh`."""
    if raw_cache_path.exists() and not force_refresh:
        return json.loads(raw_cache_path.read_text())

    params = {
        "function": "TIME_SERIES_WEEKLY",
        "symbol": ticker,
        "apikey": _api_key(),
    }
    url = f"{ALPHA_VANTAGE_URL}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers={"User-Agent": "DealLens/1.0 (research tool)"})

    try:
        with urllib.request.urlopen(request, timeout=30, context=_ssl_context()) as response:
            raw_bytes = response.read()
    except urllib.error.HTTPError as exc:
        raise MarketDataError(f"Alpha Vantage request failed: {exc.code} {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise MarketDataError(f"Alpha Vantage request failed: {exc.reason}") from exc

    data = json.loads(raw_bytes)

    # Alpha Vantage returns HTTP 200 even for errors, invalid symbols, and
    # rate-limit responses -- the payload shape is the only way to tell.
    # Never cache a non-data response as if it were a real (empty) result.
    if "Weekly Time Series" not in data:
        message = data.get("Error Message") or data.get("Note") or data.get("Information") or json.dumps(data)[:300]
        raise MarketDataError(f"Alpha Vantage did not return price data for {ticker!r}: {message}")

    raw_cache_path.parent.mkdir(parents=True, exist_ok=True)
    raw_cache_path.write_text(json.dumps(data, indent=2), newline="\n")
    return data


def parse_weekly_prices(raw: dict) -> list[MarketPrice]:
    """Pure function, no I/O: Alpha Vantage's raw shape -> a clean,
    ascending-by-date list of (date, close)."""
    series = raw.get("Weekly Time Series", {})
    prices = [
        MarketPrice(date=date_str, close=float(fields["4. close"]))
        for date_str, fields in series.items()
    ]
    prices.sort(key=lambda p: p.date)
    return prices


def load_parsed_prices(parsed_path: Path) -> list[MarketPrice]:
    """Load the already-parsed {TICKER}_prices.json (written by
    fetch_market_data.py) directly, without re-deriving it from the raw
    Alpha Vantage cache."""
    rows = json.loads(parsed_path.read_text())
    return [MarketPrice(date=row["date"], close=row["close"]) for row in rows]


def find_price_on_or_after(prices: list[MarketPrice], target_date: str) -> MarketPrice | None:
    """The first cached close ON OR AFTER `target_date` (a weekly close --
    see module docstring).

    Used to align a fundamentals period to the market price as of when it
    became PUBLIC (the filing date), not the period it covers -- pairing a
    period-end price with fundamentals not yet disclosed on that date would
    be look-ahead bias: the market didn't know a quarter's EPS on the day
    the quarter ended, only once the 10-Q/10-K was filed, often 30-90 days
    later. `prices` must be pre-sorted ascending by date (parse_weekly_prices
    already guarantees this).

    None if `target_date` falls entirely after the cached price history
    (e.g. a filing more recent than the last cached close) -- never guess a
    price that isn't there."""
    dates = [p.date for p in prices]
    idx = bisect.bisect_left(dates, target_date)
    if idx >= len(prices):
        return None
    return prices[idx]
