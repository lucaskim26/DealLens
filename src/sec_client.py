"""Minimal client for the SEC EDGAR XBRL "company facts" API.

Docs: https://www.sec.gov/edgar/sec-api-documentation

SEC requires a descriptive User-Agent identifying the requester (name/app +
contact) on every request, and asks that automated tools stay under a
reasonable request rate. This client makes a single request per run and
caches the raw response to disk, so re-runs don't re-hit SEC unless asked to.
"""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from pathlib import Path

SEC_USER_AGENT = "DealLens research prototype lucasvkim@gmail.com"
COMPANY_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"


def _ssl_context() -> ssl.SSLContext:
    """Default SSL context, preferring certifi's CA bundle if installed.

    Some macOS python.org builds ship without a usable system CA bundle,
    which makes stdlib urllib fail cert verification for any HTTPS request.
    certifi is optional here; if it isn't installed we fall back to
    whatever ssl.create_default_context() finds.
    """
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


class SecRequestError(RuntimeError):
    pass


def fetch_company_facts(cik: int, raw_cache_path: Path, force_refresh: bool = False) -> dict:
    """Fetch SEC company facts for a given CIK.

    Returns the parsed JSON. Always writes the exact raw response bytes to
    `raw_cache_path` (source of truth, untouched by normalization). If a
    cached copy already exists and `force_refresh` is False, the cached copy
    is used instead of calling SEC again.
    """
    if raw_cache_path.exists() and not force_refresh:
        return json.loads(raw_cache_path.read_text())

    url = COMPANY_FACTS_URL.format(cik=cik)
    request = urllib.request.Request(url, headers={"User-Agent": SEC_USER_AGENT})

    try:
        with urllib.request.urlopen(request, timeout=30, context=_ssl_context()) as response:
            raw_bytes = response.read()
    except urllib.error.HTTPError as exc:
        raise SecRequestError(f"SEC request failed: {exc.code} {exc.reason} ({url})") from exc
    except urllib.error.URLError as exc:
        raise SecRequestError(f"SEC request failed: {exc.reason} ({url})") from exc

    raw_cache_path.parent.mkdir(parents=True, exist_ok=True)
    raw_cache_path.write_bytes(raw_bytes)

    return json.loads(raw_bytes)
