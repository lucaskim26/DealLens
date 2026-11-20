"""S1: the comparison tool measures what it claims to measure.

Every predicate is tested on synthetic trees, including the boundaries that
decide a finding either way. The point of this file is that the headline
number in a publication-integrity report is reproducible by someone who did
not write the script.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.price_vintage import PRICE_VINTAGE_MAX_DAYS
from tools.compare_artifacts import (
    Duplicate,
    Output,
    compare,
    detect_layout,
    is_revalued,
    is_stale,
    load_tree,
    main,
)


def output(
    *, ticker="MELI", metric="pe_ratio", period_type="FY", end="2020-12-31",
    value=10.0, price=100.0, price_date="2021-02-25",
) -> Output:
    return Output(
        ticker=ticker, metric=metric, period_type=period_type, end=end,
        value=value, price=price, price_date=price_date,
    )


def row(*, period_type="FY", end="2020-12-31", value=10.0,
        price=100.0, price_date="2021-02-25") -> dict:
    inputs = [{"metric": "diluted_eps", "period_type": period_type,
               "fiscal_year": 2020, "end": end, "value": 1.0}]
    if price is not None:
        inputs.append({"metric": "market_price", "period_type": "weekly",
                       "fiscal_year": 2021, "end": price_date, "value": price})
    return {
        "metric": "pe_ratio", "label": "P/E", "period_type": period_type,
        "fiscal_year": 2020, "end": end, "value": value, "unit": "ratio",
        "inputs": inputs,
    }


class LayoutDetectionTests(unittest.TestCase):
    """A caller must not be able to mislabel a tree and get a silently
    wrong comparison, so the layout is read off disk, not passed in."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_published_layout_is_ticker_directories(self):
        (self.root / "MELI").mkdir()
        (self.root / "MELI" / "valuation.json").write_text("{}")
        self.assertEqual(detect_layout(self.root), "published")

    def test_backend_layout_is_prefixed_files(self):
        (self.root / "MELI_valuation.json").write_text("{}")
        self.assertEqual(detect_layout(self.root), "backend")

    def test_a_tree_with_neither_shape_is_refused(self):
        (self.root / "something_else.json").write_text("{}")
        with self.assertRaises(FileNotFoundError):
            detect_layout(self.root)

    def test_a_missing_directory_is_refused(self):
        with self.assertRaises(FileNotFoundError):
            detect_layout(self.root / "nope")


class LoadTests(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def _backend(self, ticker: str, by_metric: dict) -> None:
        (self.root / f"{ticker}_valuation.json").write_text(json.dumps(by_metric))

    def test_the_market_price_input_is_carried_onto_the_output(self):
        self._backend("MELI", {"pe_ratio": [row(price=66.25, price_date="2011-02-25")]})
        loaded, _ = load_tree(self.root)
        out = loaded[("MELI", "pe_ratio", "FY", "2020-12-31")]
        self.assertEqual(out.price, 66.25)
        self.assertEqual(out.price_date, "2011-02-25")

    def test_an_output_with_no_price_input_loads_with_none(self):
        self._backend("MELI", {"pe_ratio": [row(price=None)]})
        outputs, _ = load_tree(self.root)
        out = outputs[("MELI", "pe_ratio", "FY", "2020-12-31")]
        self.assertIsNone(out.price)
        self.assertIsNone(out.price_date)
        self.assertIsNone(out.lag_days)

    def test_two_outputs_claiming_one_period_are_reported_as_a_duplicate(self):
        """Found in the real data while building this tool: both trees hold
        8 of these on pe_ratio. The tool must measure such a tree, not
        refuse it -- but the ambiguity must not vanish either."""
        self._backend("MELI", {"pe_ratio": [row(value=10.0), row(value=11.0)]})
        outputs, duplicates = load_tree(self.root)
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(duplicates[0].values, (10.0, 11.0))
        self.assertEqual(duplicates[0].metric, "pe_ratio")

    def test_the_first_of_a_duplicated_pair_is_kept_deterministically(self):
        # An arbitrary choice, but never an order-dependent one: the tool
        # cannot know which value is correct, and says so by reporting it.
        self._backend("MELI", {"pe_ratio": [row(value=10.0), row(value=11.0)]})
        outputs, _ = load_tree(self.root)
        self.assertEqual(outputs[("MELI", "pe_ratio", "FY", "2020-12-31")].value, 10.0)

    def test_a_tree_with_no_duplicates_reports_none(self):
        self._backend("MELI", {"pe_ratio": [row(end="2020-12-31"), row(end="2019-12-31")]})
        _, duplicates = load_tree(self.root)
        self.assertEqual(duplicates, [])

    def test_lag_is_measured_from_period_end_to_price_date(self):
        out = output(end="2020-12-31", price_date="2021-01-30")
        self.assertEqual(out.lag_days, 30)


class StalenessTests(unittest.TestCase):
    """src/price_vintage.py accepts exactly the threshold and refuses one
    day more. This tool must agree, or the two will disagree about the
    same output."""

    def test_exactly_the_threshold_is_not_stale(self):
        out = output(end="2020-01-01", price_date="2020-06-29")  # 180 days
        self.assertEqual(out.lag_days, PRICE_VINTAGE_MAX_DAYS)
        self.assertFalse(is_stale(out, PRICE_VINTAGE_MAX_DAYS))

    def test_one_day_beyond_the_threshold_is_stale(self):
        out = output(end="2020-01-01", price_date="2020-06-30")  # 181 days
        self.assertEqual(out.lag_days, PRICE_VINTAGE_MAX_DAYS + 1)
        self.assertTrue(is_stale(out, PRICE_VINTAGE_MAX_DAYS))

    def test_a_price_before_the_period_end_is_not_stale_by_this_rule(self):
        # Look-ahead is a different defect with a different guard; this
        # predicate is only about a price too far AFTER the period.
        out = output(end="2020-12-31", price_date="2020-06-30")
        self.assertLess(out.lag_days, 0)
        self.assertFalse(is_stale(out, PRICE_VINTAGE_MAX_DAYS))

    def test_an_output_with_no_price_is_never_stale(self):
        self.assertFalse(is_stale(output(price=None, price_date=None), 180))

    def test_the_threshold_is_a_parameter_not_a_constant(self):
        out = output(end="2020-01-01", price_date="2020-03-01")  # 60 days
        self.assertFalse(is_stale(out, 180))
        self.assertTrue(is_stale(out, 30))


class RevaluationTests(unittest.TestCase):

    def test_identical_values_are_not_revalued(self):
        self.assertFalse(is_revalued(output(value=10.0), output(value=10.0), 0.005))

    def test_a_change_inside_the_tolerance_is_not_reported(self):
        self.assertFalse(is_revalued(output(value=10.04), output(value=10.0), 0.005))

    def test_a_change_beyond_the_tolerance_is_reported(self):
        self.assertTrue(is_revalued(output(value=10.06), output(value=10.0), 0.005))

    def test_tolerance_zero_reports_the_smallest_real_change(self):
        self.assertTrue(is_revalued(output(value=10.001), output(value=10.0), 0.0))

    def test_float_noise_is_not_a_finding_even_at_tolerance_zero(self):
        # The absolute floor exists for exactly this: a last-bit difference
        # is not a revaluation.
        self.assertFalse(is_revalued(output(value=10.0 + 1e-12), output(value=10.0), 0.0))

    def test_a_right_value_of_zero_does_not_make_everything_a_finding(self):
        self.assertFalse(is_revalued(output(value=0.0), output(value=0.0), 0.005))
        self.assertTrue(is_revalued(output(value=0.5), output(value=0.0), 0.005))

    def test_the_tolerance_is_relative_to_the_right_hand_reference(self):
        # 1% of 100 is 1.0, so a change of 0.9 is inside and 1.1 outside.
        self.assertFalse(is_revalued(output(value=100.9), output(value=100.0), 0.01))
        self.assertTrue(is_revalued(output(value=101.1), output(value=100.0), 0.01))


class CompareTests(unittest.TestCase):

    def test_a_key_missing_on_the_right_is_withdrawn(self):
        left = {output().key: output()}
        findings = compare(left, {}, 0.005, 180)
        self.assertEqual(len(findings.withdrawn), 1)
        self.assertEqual(findings.revalued, [])

    def test_a_key_missing_on_the_left_is_reported_as_added_not_ignored(self):
        """A comparison that only walked the left's keys would never see a
        metric the newer engine introduced."""
        right = {output().key: output()}
        findings = compare({}, right, 0.005, 180)
        self.assertEqual(len(findings.added), 1)
        self.assertEqual(findings.withdrawn, [])

    def test_withdrawn_and_revalued_are_mutually_exclusive(self):
        left = {output(value=10.0).key: output(value=10.0)}
        right = {output(value=99.0).key: output(value=99.0)}
        findings = compare(left, right, 0.005, 180)
        self.assertEqual(findings.withdrawn, [])
        self.assertEqual(len(findings.revalued), 1)

    def test_an_output_can_be_both_withdrawn_and_stale(self):
        """The predicates overlap, which is why the union is the headline
        rather than the sum."""
        stale = output(end="2008-12-31", price_date="2011-02-25")
        findings = compare({stale.key: stale}, {}, 0.005, 180)
        self.assertEqual(len(findings.withdrawn), 1)
        self.assertEqual(len(findings.stale), 1)
        self.assertEqual(len(findings.union_keys), 1)

    def test_the_union_counts_each_key_once(self):
        a = output(metric="pe_ratio", end="2008-12-31", price_date="2011-02-25")
        b = output(metric="price_to_book", value=5.0)
        left = {a.key: a, b.key: b}
        right = {b.key: output(metric="price_to_book", value=50.0)}
        findings = compare(left, right, 0.005, 180)
        # a: withdrawn AND stale. b: revalued.
        self.assertEqual(len(findings.union_keys), 2)

    def test_staleness_is_evaluated_on_the_left_regardless_of_the_right(self):
        stale = output(end="2008-12-31", price_date="2011-02-25")
        findings = compare({stale.key: stale}, {stale.key: stale}, 0.005, 180)
        self.assertEqual(findings.withdrawn, [])
        self.assertEqual(findings.revalued, [])
        self.assertEqual(len(findings.stale), 1)


class CliTests(unittest.TestCase):
    """The exit code is what a reviewer or a CI step reads."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.left = self.root / "left"
        self.right = self.root / "right"
        self.left.mkdir()
        self.right.mkdir()

    def _write(self, root: Path, ticker: str, by_metric: dict) -> None:
        (root / f"{ticker}_valuation.json").write_text(json.dumps(by_metric))

    def test_identical_trees_exit_zero(self):
        clean = {"pe_ratio": [row(end="2020-12-31", price_date="2021-02-25")]}
        self._write(self.left, "MELI", clean)
        self._write(self.right, "MELI", clean)
        code = main(["--left", str(self.left), "--right", str(self.right)])
        self.assertEqual(code, 0)

    def test_findings_exit_one(self):
        self._write(self.left, "MELI", {"pe_ratio": [row(value=10.0)]})
        self._write(self.right, "MELI", {"pe_ratio": [row(value=99.0)]})
        code = main(["--left", str(self.left), "--right", str(self.right)])
        self.assertEqual(code, 1)

    def test_a_duplicated_key_alone_exits_one_even_when_values_agree(self):
        """Otherwise a tree whose every value matches would pass while
        still holding two answers for one question."""
        both = {"pe_ratio": [row(value=10.0), row(value=10.0)]}
        self._write(self.left, "MELI", both)
        self._write(self.right, "MELI", both)
        out = self.root / "report.json"
        code = main(["--left", str(self.left), "--right", str(self.right), "--json", str(out)])
        self.assertEqual(code, 1)
        report = json.loads(out.read_text())
        self.assertEqual(report["totals"]["union"], 0)
        self.assertEqual(report["totals"]["duplicate_keys_left"], 1)

    def test_a_bad_tree_exits_two_rather_than_reporting_no_findings(self):
        code = main(["--left", str(self.root / "nope"), "--right", str(self.right)])
        self.assertEqual(code, 2)

    def test_the_json_report_records_the_parameters_actually_used(self):
        self._write(self.left, "MELI", {"pe_ratio": [row(value=10.0)]})
        self._write(self.right, "MELI", {"pe_ratio": [row(value=99.0)]})
        out = self.root / "report.json"
        main(["--left", str(self.left), "--right", str(self.right),
              "--tolerance", "0.25", "--vintage-max-days", "90",
              "--left-engine", "asserted-left", "--json", str(out)])
        report = json.loads(out.read_text())
        self.assertEqual(report["parameters"]["tolerance"], 0.25)
        self.assertEqual(report["parameters"]["vintage_max_days"], 90)
        # The operator's claim is recorded AS a claim -- the field name
        # itself says so, because nothing in either tree proves it.
        self.assertEqual(
            report["parameters"]["left_engine_asserted_by_operator"], "asserted-left"
        )

    def test_tolerance_changes_the_finding_count_in_the_expected_direction(self):
        self._write(self.left, "MELI", {"pe_ratio": [row(value=10.1)]})
        self._write(self.right, "MELI", {"pe_ratio": [row(value=10.0)]})
        out = self.root / "report.json"

        main(["--left", str(self.left), "--right", str(self.right),
              "--tolerance", "0.005", "--json", str(out)])
        self.assertEqual(json.loads(out.read_text())["totals"]["revalued"], 1)

        main(["--left", str(self.left), "--right", str(self.right),
              "--tolerance", "0.5", "--json", str(out)])
        self.assertEqual(json.loads(out.read_text())["totals"]["revalued"], 0)

    def test_the_default_vintage_threshold_comes_from_the_engine(self):
        self._write(self.left, "MELI", {"pe_ratio": [row()]})
        self._write(self.right, "MELI", {"pe_ratio": [row()]})
        out = self.root / "report.json"
        main(["--left", str(self.left), "--right", str(self.right), "--json", str(out)])
        self.assertEqual(
            json.loads(out.read_text())["parameters"]["vintage_max_days"],
            PRICE_VINTAGE_MAX_DAYS,
        )


if __name__ == "__main__":
    unittest.main()
