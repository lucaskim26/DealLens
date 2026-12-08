"""Milestone 16.3 (D1): the backend's valuation-metric list and the
frontend's mirror of it may never drift apart.

`src/synthesis.py` owns `_ALL_VALUATION_METRICS`. The frontend keeps a copy
as `VALUATION_METRICS` in `frontend/src/lib/provenanceFlags.ts`, which it
uses to decide which metrics' provenance an aggregate valuation reading
must disclose. If the backend gained a metric the frontend did not know,
that metric's provenance warning could be silently dropped.

This test imports the real backend constant and parses the frontend line;
`frontend/src/lib/valuationMetrics.test.ts` does the mirror image. A change
on either side therefore fails whichever suite its author runs. Missing,
extra and reordered metrics are each reported by name.

Read-only: it opens one source file and touches no data.

Run with:
    python3 -m unittest discover -s tests
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from src.synthesis import _ALL_VALUATION_METRICS  # noqa: E402

FRONTEND_SOURCE = ROOT / "frontend" / "src" / "lib" / "provenanceFlags.ts"

_PATTERN = re.compile(
    r"^export const VALUATION_METRICS\s*=\s*\[([^\]]*)\]\s*as const;", re.MULTILINE
)


def frontend_valuation_metrics(source: str) -> list[str]:
    """The string literals in the `VALUATION_METRICS` array.

    Raises -- never returns [] -- when the declaration cannot be found, so a
    rename or reshape fails this test instead of passing it against nothing.
    """
    match = _PATTERN.search(source)
    if match is None:
        raise AssertionError(
            "could not find `export const VALUATION_METRICS = [...] as const;` in "
            f"{FRONTEND_SOURCE} -- if it was renamed or reshaped, update this parser "
            "AND the frontend mirror test"
        )
    names = re.findall(r"[\"']([^\"']+)[\"']", match.group(1))
    if not names:
        raise AssertionError("`VALUATION_METRICS` parsed as empty")
    return names


class ValuationMetricsParityTest(unittest.TestCase):
    """Not skipped when the frontend is absent: it lives in this repository,
    and a parity test that silently skips never runs."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.backend = list(_ALL_VALUATION_METRICS)
        cls.frontend = frontend_valuation_metrics(FRONTEND_SOURCE.read_text(encoding="utf-8"))

    def test_frontend_has_no_extra_metric(self) -> None:
        self.assertEqual([m for m in self.frontend if m not in self.backend], [])

    def test_frontend_misses_no_backend_metric(self) -> None:
        self.assertEqual([m for m in self.backend if m not in self.frontend], [])

    def test_same_order(self) -> None:
        self.assertEqual(self.frontend, self.backend)

    def test_parser_contract(self) -> None:
        added = frontend_valuation_metrics(
            'export const VALUATION_METRICS = ["pe_ratio", "price_to_book", "fcf_yield", "ev_ebitda"] as const;'
        )
        self.assertEqual([m for m in added if m not in self.backend], ["ev_ebitda"])
        removed = frontend_valuation_metrics(
            'export const VALUATION_METRICS = ["pe_ratio", "fcf_yield"] as const;'
        )
        self.assertEqual([m for m in self.backend if m not in removed], ["price_to_book"])
        with self.assertRaises(AssertionError):
            frontend_valuation_metrics("const OTHER = [] as const;")


if __name__ == "__main__":
    unittest.main()
