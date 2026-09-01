"""Tests for Milestone 15.7's quarterly reconstruction (src/derive.py).

Run with:
    python3 -m unittest discover -s tests

Two halves, testing different things:

  * Guard tests, on hand-built facts. Each guard gets a case that trips it
    and, where the distinction matters, a neighbouring case that must NOT
    trip it -- a guard that rejects everything would pass a one-sided test.

  * The reconciliation invariant, on all 16 companies' real SEC data. See
    ReconciliationInvariantTests for what that does and does not prove.
"""

from __future__ import annotations

import json
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.derive import _DERIVABLE_METRICS, _METHODS, derive_quarterly_facts
from src.models import NormalizedFact
from src.normalize import normalize_all

RAW_DIR = Path(__file__).parent.parent / "data" / "raw"


def fact(
    *,
    metric: str = "revenue",
    period_type: str,
    fiscal_year: int = 2024,
    fiscal_period: str | None,
    start: str | None,
    end: str,
    value: float,
    revision_type: str = "none",
    concept: str = "Revenues",
    derivation=None,
) -> NormalizedFact:
    """A NormalizedFact with only the fields these tests care about varied.
    Every field is passed explicitly -- NormalizedFact defaults nothing but
    `derivation`, and these tests should break if that changes."""
    return NormalizedFact(
        metric=metric,
        label=metric.replace("_", " ").title(),
        statement="income_statement",
        concept=concept,
        unit="USD",
        period_type=period_type,
        fiscal_year=fiscal_year,
        fiscal_period=fiscal_period,
        start=start,
        end=end,
        value=value,
        form="10-Q",
        filed="2024-07-31",
        accession_number=f"acc-{period_type}-{end}",
        filing_fiscal_year=fiscal_year,
        filing_fiscal_period=fiscal_period,
        revision_type=revision_type,
        original_value=None,
        original_form=None,
        original_filed=None,
        original_accession_number=None,
        derivation=derivation,
    )


def q1(**kw) -> NormalizedFact:
    base = dict(period_type="Q", fiscal_period="Q1", start="2024-01-01", end="2024-03-31", value=100.0)
    return fact(**{**base, **kw})


def h1(**kw) -> NormalizedFact:
    base = dict(period_type="YTD-H1", fiscal_period="Q2", start="2024-01-01", end="2024-06-30", value=250.0)
    return fact(**{**base, **kw})


def m9(**kw) -> NormalizedFact:
    base = dict(period_type="YTD-9M", fiscal_period="Q3", start="2024-01-01", end="2024-09-30", value=400.0)
    return fact(**{**base, **kw})


def fy(**kw) -> NormalizedFact:
    base = dict(period_type="FY", fiscal_period="FY", start="2024-01-01", end="2024-12-31", value=600.0)
    return fact(**{**base, **kw})


def run(facts: list[NormalizedFact], metric: str = "revenue"):
    out, stats = derive_quarterly_facts({metric: facts})
    return [f for f in out[metric] if f.derivation is not None], stats


class DerivationArithmeticTests(unittest.TestCase):

    def test_q2_is_h1_minus_q1(self):
        derived, _ = run([q1(), h1()])
        self.assertEqual(len(derived), 1)
        d = derived[0]
        self.assertEqual(d.value, 150.0)
        self.assertEqual(d.period_type, "Q")
        self.assertEqual(d.fiscal_period, "Q2")
        self.assertEqual(d.start, "2024-04-01")  # the day after Q1 ends
        self.assertEqual(d.end, "2024-06-30")

    def test_all_three_quarters_derive_from_one_year(self):
        derived, stats = run([q1(), h1(), m9(), fy()])
        self.assertEqual({d.fiscal_period: d.value for d in derived},
                         {"Q2": 150.0, "Q3": 150.0, "Q4": 200.0})
        self.assertEqual(stats["by_quarter"], {"Q2": 1, "Q3": 1, "Q4": 1})

    def test_derivation_records_both_operands(self):
        derived, _ = run([q1(), h1()])
        d = derived[0].derivation
        self.assertEqual(d.method, "ytd_subtraction")
        roles = {o.role: o for o in d.operands}
        self.assertEqual(roles["minuend"].value, 250.0)
        self.assertEqual(roles["minuend"].period_type, "YTD-H1")
        self.assertEqual(roles["subtrahend"].value, 100.0)
        self.assertEqual(roles["subtrahend"].period_type, "Q")
        # Principle 2: the arithmetic must be restatable from this record
        # alone, without going back to the fact set.
        self.assertEqual(roles["minuend"].value - roles["subtrahend"].value, derived[0].value)

    def test_reported_facts_never_get_a_derivation(self):
        out, _ = derive_quarterly_facts({"revenue": [q1(), h1()]})
        reported = [f for f in out["revenue"] if f.derivation is None]
        self.assertEqual(len(reported), 2)

    def test_negative_result_is_kept(self):
        # A loss-making quarter inside a profitable half-year is a real
        # outcome, not a sign the derivation went wrong. Nothing may clamp,
        # drop or flip it.
        derived, _ = run([q1(metric="net_income", value=100.0),
                          h1(metric="net_income", value=40.0)], metric="net_income")
        self.assertEqual(derived[0].value, -60.0)


class GuardTests(unittest.TestCase):

    def test_guard1_non_whitelisted_metric_is_refused(self):
        # Same shape that derives fine for revenue.
        derived, _ = run([q1(metric="total_assets"), h1(metric="total_assets")], metric="total_assets")
        self.assertEqual(derived, [])

    def test_guard1_whitelist_excludes_stocks_and_averages(self):
        for metric in ("total_assets", "shareholders_equity", "diluted_eps",
                       "diluted_shares_outstanding", "current_liabilities"):
            self.assertNotIn(metric, _DERIVABLE_METRICS)

    def test_guard2_operands_from_different_fiscal_years_never_pair(self):
        derived, _ = run([q1(fiscal_year=2023), h1(fiscal_year=2024)])
        self.assertEqual(derived, [])

    def test_guard3_unknown_fiscal_period_is_refused(self):
        # fiscal_period=None means normalize.py could not trust ANY
        # occurrence to say which quarter this is. Guessing is the failure
        # mode the whole project is built to avoid.
        derived, _ = run([q1(fiscal_period=None), h1()])
        self.assertEqual(derived, [])

    def test_guard4_material_restatement_operand_blocks(self):
        for restated in ([q1(revision_type="material_restatement"), h1()],
                         [q1(), h1(revision_type="material_restatement")]):
            derived, stats = run(restated)
            self.assertEqual(derived, [])
            self.assertEqual(stats["restated_operand"], 1)

    def test_guard4_precision_change_is_allowed_but_recorded(self):
        derived, _ = run([q1(revision_type="precision_change"), h1()])
        self.assertEqual(len(derived), 1)
        # The derived fact itself was never filed, so it was never revised.
        self.assertEqual(derived[0].revision_type, "none")
        # But the operand's state survives, so the residual risk is visible.
        sub = next(o for o in derived[0].derivation.operands if o.role == "subtrahend")
        self.assertEqual(sub.revision_type, "precision_change")

    def test_guard5_never_derives_from_a_derived_operand(self):
        # Q3 = 9M - H1 must refuse a DERIVED H1. Principle 5: every derived
        # value stays exactly one subtraction away from filed facts.
        derived_h1 = h1(derivation=run([q1(), h1()])[0][0].derivation)
        out, stats = derive_quarterly_facts({"revenue": [derived_h1, m9()]})
        self.assertEqual([f for f in out["revenue"] if f.derivation is not None], [derived_h1])
        self.assertEqual(stats["derived_operand"], 1)

    def test_guard5_chain_cannot_form_within_one_pass(self):
        # Q2 derives here; the Q3 method must not then consume it. Only a
        # reported H1 can feed Q3, and there isn't one.
        derived, _ = run([q1(), h1(), m9()])
        self.assertEqual({d.fiscal_period for d in derived}, {"Q2", "Q3"})
        for d in derived:
            for o in d.derivation.operands:
                self.assertIn(o.period_type, ("Q", "YTD-H1", "YTD-9M", "FY"))
        # Q3's operands must both be the reported 9M and reported H1.
        q3 = next(d for d in derived if d.fiscal_period == "Q3")
        self.assertEqual({o.value for o in q3.derivation.operands}, {400.0, 250.0})

    def test_guard6_differing_start_days_never_pair_at_all(self):
        # Operands are indexed BY their first day, so two periods that do
        # not share one are never even offered to a method. This is the
        # structural half of guard 6: it cannot be reached by a check that
        # someone later forgets to run.
        derived, stats = run([q1(start="2024-02-01"), h1()])
        self.assertEqual(derived, [])
        # Two unmatched first days, each tried against all three methods and
        # each missing its partner: the pair is never considered together.
        self.assertEqual(stats["missing_operand"], 2 * len(_METHODS))

    def test_guard6_minuend_must_extend_past_the_subtrahend(self):
        # Same first day, but the "half year" ends no later than the
        # quarter: there is no span left to name, and subtracting anyway
        # would invent one.
        derived, stats = run([q1(), h1(end="2024-03-31")])
        self.assertEqual(derived, [])
        self.assertEqual(stats["not_nested"], 1)

    def test_guard7_reported_quarter_wins(self):
        reported_q2 = fact(period_type="Q", fiscal_period="Q2", start="2024-04-01",
                           end="2024-06-30", value=999.0)
        out, stats = derive_quarterly_facts({"revenue": [q1(), h1(), reported_q2]})
        derived = [f for f in out["revenue"] if f.derivation is not None]
        self.assertEqual(derived, [])
        self.assertEqual(stats["already_reported"], 1)
        # The filer's own number is untouched, not overwritten by 150.0.
        # Filtered to period_type "Q" because the H1 cumulative ends on the
        # same day -- sharing an end date is normal across period types.
        self.assertEqual(
            [f.value for f in out["revenue"] if f.end == "2024-06-30" and f.period_type == "Q"],
            [999.0],
        )

    def test_guard8_implausible_span_is_refused(self):
        # A "Q1" that really ran five months would leave a ~one-month
        # residue. Every other guard passes; only the length betrays it.
        derived, stats = run([q1(end="2024-05-31"), h1()])
        self.assertEqual(derived, [])
        self.assertEqual(stats["implausible_length"], 1)

    def test_input_mapping_is_not_mutated(self):
        facts = [q1(), h1()]
        original = list(facts)
        derive_quarterly_facts({"revenue": facts})
        self.assertEqual(facts, original)


class _RealDataTestCase(unittest.TestCase):
    """Shared normalization of all 16 companies' real SEC filings.

    Real data, not fixtures, because the bugs these tests are for --
    an operand taken from the wrong fiscal year, a period boundary read
    one day off, float error accumulating over ~1,300 subtractions -- are
    exactly the bugs a hand-built pair cannot express.
    """

    @classmethod
    def setUpClass(cls):
        if not RAW_DIR.exists() or not any(RAW_DIR.glob("CIK*.json")):
            raise unittest.SkipTest("no raw SEC data in data/raw")
        cls.by_company = {
            path.stem: normalize_all(json.loads(path.read_text()))[0]
            for path in sorted(RAW_DIR.glob("CIK*.json"))
        }

    @staticmethod
    def _tile(cumulative: NormalizedFact, quarters_by_start: dict[str, NormalizedFact]):
        """The chain of consecutive quarters exactly covering `cumulative`,
        or None if the period is not fully tiled.

        Walks by DATE -- each quarter must begin the day after the previous
        one ends -- rather than by collecting facts that share a fiscal-year
        label. Labels are not adequate for this: across these 16 companies
        there are 40 cases where one `fiscal_year` value covers periods from
        two different fiscal years, and a label-based chain would silently
        mix them and then report the mismatch as a reconciliation failure.
        """
        parts: list[NormalizedFact] = []
        cursor = cumulative.start
        while cursor is not None and cursor < cumulative.end:
            quarter = quarters_by_start.get(cursor)
            if quarter is None or len(parts) >= 4:
                return None
            parts.append(quarter)
            cursor = (date.fromisoformat(quarter.end) + timedelta(days=1)).isoformat()
        if len(parts) < 2 or parts[-1].end != cumulative.end:
            return None
        return parts

    def _chains(self):
        """(cik, metric, cumulative, parts) for every reported cumulative
        fact that is exactly tiled by quarters, at least one of them
        derived."""
        for cik, by_metric in self.by_company.items():
            for metric in sorted(_DERIVABLE_METRICS):
                facts = by_metric.get(metric, [])
                by_start = {f.start: f for f in facts if f.period_type == "Q" and f.start}
                for cum in facts:
                    if cum.period_type not in ("YTD-H1", "YTD-9M", "FY") or not cum.start:
                        continue
                    parts = self._tile(cum, by_start)
                    if parts and any(p.derivation is not None for p in parts):
                        yield cik, metric, cum, parts


class ReconciliationInvariantTests(_RealDataTestCase):
    """THE RECONCILIATION INVARIANT

        Every derived quarterly fact must reconcile back to its
        independently reported cumulative fact using the original reported
        operands -- tested for Q2/H1, Q3/9M and Q4/FY.

    What this proves, stated precisely so it is not oversold. The identity
    is algebraic: Q2 is DEFINED as H1 - Q1, so Q1 + Q2 == H1 cannot fail on
    arithmetic grounds. What it can fail on is the IMPLEMENTATION -- an
    operand pulled from the wrong fiscal year, a sign inversion, a crossed
    metric, an off-by-one period boundary, float error accumulating across
    ~1,300 derivations. It is a guard on this module's code, and it is run
    over every company because that is where such a bug would surface.

    It is NOT evidence that a derived quarter matches what the filer would
    have reported. That claim is tested separately and much more harshly,
    against genuinely independent reported values, in
    CounterfactualValidationTests below.
    """

    def test_pure_derived_chains_reconcile_exactly(self):
        """Where every quarter after the first was derived, the chain
        telescopes and MUST land exactly on the filed cumulative. This is
        the strict half of the invariant: no tolerance for judgement, only
        for binary floating point."""
        checked = 0
        failures = []
        for cik, metric, cum, parts in self._chains():
            if any(p.derivation is None for p in parts[1:]):
                continue  # mixed chain; see the test below
            checked += 1
            total = sum(p.value for p in parts)
            # Operands are exact filed amounts, but summing four figures in
            # the hundreds of billions can leave a sub-cent binary residue.
            if abs(total - cum.value) > max(1.0, abs(cum.value) * 1e-9):
                failures.append(
                    f"{cik} {metric} {cum.period_type} {cum.end}: quarters sum to "
                    f"{total:,.2f} but the filed cumulative is {cum.value:,.2f}"
                )
        self.assertEqual(failures, [], "\n".join(failures))
        # Guards against the assertion above passing vacuously.
        self.assertGreater(checked, 1000, f"only {checked} pure chains found")

    def test_mixed_chains_reconcile_within_the_filer_s_own_rounding(self):
        """Where a chain also contains a quarter the filer tagged directly,
        it need not telescope: the filer's own reported quarters do not
        always sum to its own reported cumulative, because each is rounded
        independently. Those residues are real and are not this module's to
        fix -- but they must stay at rounding scale. A large one would mean
        a derived quarter had been spliced into the wrong period."""
        failures = []
        for cik, metric, cum, parts in self._chains():
            if all(p.derivation is not None for p in parts[1:]):
                continue
            total = sum(p.value for p in parts)
            # 5e-3 sits an order of magnitude above the worst observed
            # residue (2.7e-3: NVDA operating_income FY2016, $2M on $747M)
            # and far below any error that could move a conclusion.
            if abs(total - cum.value) > max(1.0, abs(cum.value) * 5e-3):
                failures.append(
                    f"{cik} {metric} {cum.period_type} {cum.end}: "
                    f"{total:,.0f} vs filed {cum.value:,.0f}"
                )
        self.assertEqual(failures, [], "\n".join(failures))

    def test_all_three_chain_lengths_are_exercised(self):
        """The invariant is required for Q2/H1, Q3/9M and Q4/FY. If real
        data stopped producing one of them, the tests above would quietly
        cover less than they claim to."""
        self.assertEqual(
            {cum.period_type for _, _, cum, _ in self._chains()},
            {"YTD-H1", "YTD-9M", "FY"},
        )

    def test_every_derived_fact_reproduces_its_own_stored_operands(self):
        """Provenance must not drift from the value it explains: recomputing
        minuend - subtrahend from the stored Derivation must return the
        stored value, for every derived fact in the universe."""
        checked = 0
        for cik, by_metric in self.by_company.items():
            for metric, facts in by_metric.items():
                for f in facts:
                    if f.derivation is None:
                        continue
                    ops = {o.role: o for o in f.derivation.operands}
                    self.assertEqual(set(ops), {"minuend", "subtrahend"})
                    self.assertAlmostEqual(
                        ops["minuend"].value - ops["subtrahend"].value, f.value, places=2,
                        msg=f"{cik} {metric} {f.end} does not match its own operands",
                    )
                    checked += 1
        self.assertGreater(checked, 0)

    def test_derivation_never_shadows_a_reported_quarter(self):
        """Guard 7 on real data: derivation must never produce a second fact
        for a quarter that is already covered.

        Stated as "adds no NEW collision" rather than "no metric has two
        facts for one quarter end", because two of KO's reported revenue
        quarters (ending 2010-10-01 and 2011-07-01) already collide in the
        normalized data before this module runs. That is a normalize.py
        matter and not derivation's to fix or to be blamed for -- but
        derivation must not add to it."""
        for cik, by_metric in self.by_company.items():
            raw = json.loads((RAW_DIR / f"{cik}.json").read_text())
            before, _ = normalize_all(raw, derive=False)
            for metric, facts in by_metric.items():
                def collisions(fl):
                    ends = [f.end for f in fl if f.period_type == "Q"]
                    return len(ends) - len(set(ends))
                self.assertEqual(
                    collisions(facts), collisions(before[metric]),
                    f"{cik} {metric}: derivation introduced a duplicate quarter",
                )

    def test_no_derived_fact_depends_on_another_derived_fact(self):
        """Principle 5 on real data: no derivation chain exists anywhere."""
        for cik, by_metric in self.by_company.items():
            for metric, facts in by_metric.items():
                # Keyed on (period_type, end), not end alone: a derived Q3
                # and the reported 9M it came from share an end date, so
                # matching on the date would flag every legitimate Q4.
                derived_keys = {
                    (f.period_type, f.end) for f in facts if f.derivation is not None
                }
                for f in facts:
                    if f.derivation is None:
                        continue
                    for o in f.derivation.operands:
                        self.assertNotIn(
                            (o.period_type, o.end), derived_keys,
                            f"{cik} {metric} {f.end}: operand {o.period_type} "
                            f"{o.end} is itself derived",
                        )


class CounterfactualValidationTests(_RealDataTestCase):
    """Does the derivation actually reproduce what the filer reports?

    This is the test that is NOT algebraically guaranteed, and the only one
    here whose right-hand side is independent of the derivation.

    Guard 7 means DealLens never derives a quarter the filer tagged
    directly. But those quarters exist -- 1,652 of them across the 16
    companies, on the income statement -- and each one is a held-out answer
    key. So these tests deliberately bypass guard 7, compute what the
    derivation WOULD have produced, and compare it against the number the
    company actually filed for that exact quarter.

    Measured over 1,970 such comparisons (after the guards): the derivation
    reproduces the filer's own figure exactly 87% of the time, and is
    materially wrong -- off by more than 1% -- in 0.36% of cases.

    Two limits of this evidence, stated because they matter:

      * It is almost entirely income-statement evidence. Filers tag exactly
        ONE discrete cash-flow quarter across all 16 companies, so the
        metric this milestone most wanted to fix (cash flow) cannot be
        validated this way. The method is metric-agnostic, so the rate
        carries over by argument, not by measurement.
      * The residual 0.36% is real. Those are periods a filer restated in
        substance without normalize.py being able to detect a restatement,
        because only one filing ever reported that period at that scope.
    """

    # Ceilings, not targets: they exist to catch regression, and every one
    # is set from a measured value with headroom. Tightening them as data
    # improves is fine; loosening one means the derivation got worse.
    MAX_MATERIAL_ERROR_RATE = 0.006  # measured 0.0036
    MIN_EXACT_MATCH_RATE = 0.85      # measured 0.87
    MATERIAL = 1e-2                  # >1% relative: could move a conclusion

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.comparisons = list(cls._counterfactuals())

    @classmethod
    def _counterfactuals(cls):
        """(cik, metric, quarter, end, derived_value, reported_value) for
        every quarter that the filer reported AND that the derivation could
        have produced from that filer's own cumulative disclosures."""
        for cik, by_metric in cls.by_company.items():
            for metric in sorted(_DERIVABLE_METRICS):
                facts = by_metric.get(metric, [])
                # Only reported quarters are answer keys; a derived one
                # would make this circular.
                reported_q = {
                    (f.start, f.end): f
                    for f in facts
                    if f.period_type == "Q" and f.derivation is None
                }
                operands = {
                    (f.start, f.period_type, f.fiscal_period): f
                    for f in facts
                    if f.start and f.fiscal_period and f.derivation is None
                }
                for method in _METHODS:
                    for (start, period_type, fiscal_period), minuend in operands.items():
                        if (period_type, fiscal_period) != (
                            method.minuend.period_type,
                            method.minuend.fiscal_period,
                        ):
                            continue
                        subtrahend = operands.get(
                            (start, method.subtrahend.period_type, method.subtrahend.fiscal_period)
                        )
                        if subtrahend is None or minuend.end <= subtrahend.end:
                            continue
                        # Guard 4, the one guard that demonstrably matters
                        # here: it takes the material error rate from 2.14%
                        # to 0.36%. Applied so this measures the derivation
                        # DealLens actually performs.
                        if "material_restatement" in (
                            minuend.revision_type, subtrahend.revision_type
                        ):
                            continue
                        q_start = (
                            date.fromisoformat(subtrahend.end) + timedelta(days=1)
                        ).isoformat()
                        span = (date.fromisoformat(minuend.end) - date.fromisoformat(q_start)).days + 1
                        if not 75 <= span <= 100:  # guard 8
                            continue
                        actual = reported_q.get((q_start, minuend.end))
                        if actual is None:
                            continue
                        yield (
                            cik, metric, method.target_fiscal_period, minuend.end,
                            minuend.value - subtrahend.value, actual.value,
                        )

    def _relative_errors(self):
        for *_, derived, reported in self.comparisons:
            yield abs(derived - reported) / max(abs(reported), 1.0)

    def test_there_are_enough_held_out_quarters_to_mean_something(self):
        self.assertGreater(len(self.comparisons), 1500)
        self.assertEqual(
            {c[2] for c in self.comparisons}, {"Q2", "Q3", "Q4"},
            "all three derivation methods must be validated, not just one",
        )

    def test_derivation_usually_reproduces_the_filed_quarter_exactly(self):
        exact = sum(1 for e in self._relative_errors() if e == 0.0)
        rate = exact / len(self.comparisons)
        self.assertGreaterEqual(
            rate, self.MIN_EXACT_MATCH_RATE,
            f"only {rate:.1%} of derived quarters match the filed quarter exactly",
        )

    def test_material_disagreement_stays_rare(self):
        wrong = [c for c, e in zip(self.comparisons, self._relative_errors()) if e > self.MATERIAL]
        rate = len(wrong) / len(self.comparisons)
        detail = "\n".join(
            f"    {c[0]} {c[1]} {c[2]} {c[3]}: derived {c[4]:+,.0f} vs filed {c[5]:+,.0f}"
            for c in sorted(wrong, key=lambda c: -abs(c[4] - c[5]))[:10]
        )
        self.assertLessEqual(
            rate, self.MAX_MATERIAL_ERROR_RATE,
            f"{len(wrong)} of {len(self.comparisons)} derived quarters ({rate:.2%}) differ "
            f"from the filed quarter by more than {self.MATERIAL:.0%}:\n{detail}",
        )

    def test_guard4_is_what_earns_that_rate(self):
        """Guard 4 is not decoration. Without it the material error rate is
        roughly six times higher, so if anyone ever proposes relaxing it,
        this test states the price."""
        unguarded = 0
        material = 0
        for cik, by_metric in self.by_company.items():
            for metric in sorted(_DERIVABLE_METRICS):
                facts = by_metric.get(metric, [])
                reported_q = {
                    (f.start, f.end): f for f in facts
                    if f.period_type == "Q" and f.derivation is None
                }
                operands = {
                    (f.start, f.period_type, f.fiscal_period): f
                    for f in facts if f.start and f.fiscal_period and f.derivation is None
                }
                for method in _METHODS:
                    for (start, pt, fp), minuend in operands.items():
                        if (pt, fp) != (method.minuend.period_type, method.minuend.fiscal_period):
                            continue
                        sub = operands.get(
                            (start, method.subtrahend.period_type, method.subtrahend.fiscal_period)
                        )
                        if sub is None or minuend.end <= sub.end:
                            continue
                        if "material_restatement" not in (minuend.revision_type, sub.revision_type):
                            continue  # this test is about the cases guard 4 REMOVES
                        q_start = (date.fromisoformat(sub.end) + timedelta(days=1)).isoformat()
                        actual = reported_q.get((q_start, minuend.end))
                        if actual is None:
                            continue
                        unguarded += 1
                        if abs((minuend.value - sub.value) - actual.value) / max(abs(actual.value), 1.0) > self.MATERIAL:
                            material += 1
        self.assertGreater(unguarded, 0, "no restated candidates left to demonstrate the point")
        self.assertGreater(
            material / unguarded, self.MAX_MATERIAL_ERROR_RATE * 3,
            "restated operands no longer look materially more dangerous than guarded ones -- "
            "guard 4's justification needs re-measuring",
        )


class SemanticNeutralityTests(_RealDataTestCase):
    """M15.7 adds facts. It changes no rule, threshold, weight,
    classification function, or wording. With derivation off, normalization
    must reproduce exactly what it produced before this module existed."""

    def test_derive_false_produces_no_derived_facts(self):
        path = sorted(RAW_DIR.glob("CIK*.json"))[0]
        raw = json.loads(path.read_text())
        off, report_off = normalize_all(raw, derive=False)
        on, _ = normalize_all(raw, derive=True)

        self.assertNotIn("derivation", report_off)
        for metric, facts in off.items():
            self.assertEqual([f for f in facts if f.derivation is not None], [])

    def test_derivation_only_ever_inserts(self):
        """Every reported fact survives derivation unchanged: turning the
        feature on may add quarters, but must never drop or alter one."""
        for cik, by_metric in self.by_company.items():
            raw = json.loads((RAW_DIR / f"{cik}.json").read_text())
            off, _ = normalize_all(raw, derive=False)
            for metric, facts in off.items():
                kept = [f for f in by_metric[metric] if f.derivation is None]
                self.assertEqual(kept, facts, f"{cik} {metric}: reported facts changed")
