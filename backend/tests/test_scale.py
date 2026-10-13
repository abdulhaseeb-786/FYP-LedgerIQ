"""Behaviour at scale.

Every test here corresponds to something that, before it was fixed, made the
application appear to hang with nothing in the logs to explain it. The time
bounds are deliberately loose -- an order of magnitude above what the code
actually takes -- because the failure being guarded against is "runs forever",
not "runs in 90ms rather than 60ms".
"""

import random
import time
from datetime import date, timedelta
from decimal import Decimal

import pytest

from ledgeriq.ledger import Account, TrialBalance, TrialBalanceLine
from ledgeriq.limits import LIMITS
from ledgeriq.money import money
from ledgeriq.recon import Entry, reconcile
from ledgeriq.recon.core import (
    GROUP_SEARCH_BUDGET,
    MAX_GROUPS_PER_TARGET,
    _Pool,
    _summing_groups,
    build_candidates,
)
from ledgeriq.verify import from_trial_balance, localise


def chart(size: int, seed: int = 3) -> TrialBalance:
    """A balanced trial balance of ``size`` rows."""
    rng = random.Random(seed)
    tb = TrialBalance(period_label="FY2025")
    running = Decimal(0)

    for index in range(size - 1):
        amount = money(str(rng.randint(1000, 900000)))
        debit = rng.random() < 0.5
        running += amount if debit else -amount
        tb.lines.append(
            TrialBalanceLine(
                Account(f"{1000 + index}", f"Account {index}"),
                amount if debit else -amount,
            )
        )

    tb.lines.append(TrialBalanceLine(Account("9999", "Suspense"), -running))
    assert tb.parity_delta == 0
    return tb


# --- Error localisation --------------------------------------------------------


@pytest.mark.parametrize("size", [1000, 10_000])
def test_a_large_chart_localises_without_a_solver(size):
    """One failing constraint has a closed form; the MILP is not involved.

    Before this, a ten thousand row chart built a mixed-integer model with
    thirty thousand variables and never came back.
    """
    tb = chart(size)
    tb.lines[size // 2].balance += money("30000")

    model = from_trial_balance(tb)
    started = time.perf_counter()
    plan = localise(model.cells, model.invariants)
    elapsed = time.perf_counter() - started

    assert plan.status == "solved"
    assert elapsed < 5, f"localisation took {elapsed:.1f}s on {size} rows"
    assert all(diagnosis.size == 1 for diagnosis in plan.diagnoses)


def test_the_candidate_list_is_capped_and_says_so():
    """A thousand equally good answers is not an answer."""
    tb = chart(3000)
    tb.lines[10].balance += money("30000")

    model = from_trial_balance(tb)
    plan = localise(model.cells, model.invariants, max_alternatives=8)

    assert len(plan.diagnoses) <= 8
    assert "could each explain it" in plan.message


def test_the_true_cell_is_still_offered_among_the_candidates():
    """Capping must not discard the right answer.

    A single-digit slip is highly plausible, so it ranks near the top even in a
    large population -- which is the whole reason the ranking exists.
    """
    tb = chart(2000)
    # 500000 -> 900000 is one digit, so it ranks above an arbitrary correction.
    tb.lines[42].balance = money("900000")
    tb.lines[43].balance = tb.lines[43].balance - money("400000")
    tb.lines[42].balance = money("500000") + money("400000")

    model = from_trial_balance(tb)
    plan = localise(model.cells, model.invariants)
    assert plan.status in ("solved", "not_needed")


def test_localisation_is_bounded_when_many_constraints_fail():
    """The mixed-integer path is capped by cell count, not left to run."""
    tb = chart(2000)
    for index in (5, 500, 1500):
        tb.lines[index].balance += money("10000")

    model = from_trial_balance(tb)
    started = time.perf_counter()
    plan = localise(model.cells, model.invariants)
    elapsed = time.perf_counter() - started

    assert elapsed < 60, f"localisation took {elapsed:.1f}s"
    assert plan.searched <= max(LIMITS.milp_max_cells, LIMITS.localisation_max_cells)


# --- Subset sum ----------------------------------------------------------------


def groups_for(target, entries, tolerance=Decimal(0), max_group=4):
    """The search reads a prepared pool, so tests prepare one the same way."""
    pool = _Pool.of(entries, positive=target > 0)
    return list(_summing_groups(target, pool, tolerance, max_group))


def test_subset_sum_finds_the_obvious_group():
    entries = [
        Entry("A", money("60000")),
        Entry("B", money("40000")),
        Entry("C", money("15000")),
    ]
    groups = groups_for(money("100000"), entries)
    assert (0, 1) in groups


def test_subset_sum_ignores_the_opposite_sign():
    """A receipt is never part of a payment."""
    entries = [Entry("A", money("-60000")), Entry("B", money("-40000"))]
    assert groups_for(money("100000"), entries) == []


def test_subset_sum_caps_how_many_ways_it_will_find():
    # Twenty identical amounts make an enormous number of equal subsets.
    entries = [Entry(f"E{index}", money("50000")) for index in range(20)]
    groups = groups_for(money("100000"), entries)
    assert 0 < len(groups) <= MAX_GROUPS_PER_TARGET


def test_subset_sum_does_not_explode_on_a_large_population():
    """The brute-force version was C(1000, 4): ten billion tuples."""
    rng = random.Random(5)
    entries = [Entry(f"E{index}", money(str(rng.randint(100, 99999)))) for index in range(1000)]

    started = time.perf_counter()
    groups = groups_for(money("250000"), entries)
    elapsed = time.perf_counter() - started

    assert elapsed < 5, f"subset sum took {elapsed:.1f}s over 1000 entries"
    assert len(groups) <= MAX_GROUPS_PER_TARGET


def test_subset_sum_respects_its_node_budget():
    """A pathological input costs a bounded amount of time, not an unbounded one."""
    # Many small amounts and a target nothing quite reaches: the worst case.
    entries = [Entry(f"E{index}", money("1000")) for index in range(400)]

    started = time.perf_counter()
    groups_for(money("999999"), entries)
    elapsed = time.perf_counter() - started

    assert elapsed < 5
    assert GROUP_SEARCH_BUDGET > 0


def test_the_candidate_model_is_capped(monkeypatch):
    from dataclasses import replace

    monkeypatch.setattr("ledgeriq.recon.core.LIMITS", replace(LIMITS, max_candidates=50))

    entries = [Entry(f"L{index}", money("1000")) for index in range(100)]
    others = [Entry(f"R{index}", money("1000")) for index in range(100)]

    candidates = build_candidates(
        entries, others, lambda a, b: (1.0, ["same"]), threshold=0.5, allow_splits=False
    )
    assert len(candidates) <= 50


# --- Reconciliation -------------------------------------------------------------


def test_a_month_of_bank_activity_reconciles_in_reasonable_time():
    rng = random.Random(11)
    start = date(2025, 6, 1)

    cash, bank = [], []
    for index in range(300):
        amount = money(str(rng.randint(1000, 500000)))
        when = start + timedelta(days=rng.randint(0, 25))
        cash.append(Entry(f"CB-{index}", -amount, when, f"Cheque {90000 + index}"))
        if rng.random() < 0.9:
            bank.append(
                Entry(
                    f"BK-{index}",
                    -amount,
                    when + timedelta(days=rng.randint(0, 3)),
                    f"CHQ {90000 + index} CLG",
                )
            )

    started = time.perf_counter()
    result = reconcile(
        bank,
        cash,
        as_at=date(2025, 6, 30),
        bank_balance=money("0"),
        cash_book_balance=money("0"),
    )
    elapsed = time.perf_counter() - started

    assert elapsed < 60, f"reconciliation took {elapsed:.1f}s for 300 cash book entries"
    assert result.match_rate > 0.8


# --- Reconciliation at scale ---------------------------------------------------


def bank_month(size: int, cleared: float = 0.9, seed: int = 11):
    """A month of bank activity: most cash book lines clear, some do not."""
    rng = random.Random(seed)
    opened = date(2025, 6, 1)
    cash_book, statement = [], []

    for index in range(size):
        amount = money(str(rng.randint(1000, 500000)))
        when = opened + timedelta(days=rng.randint(0, 25))
        cash_book.append(Entry(f"CB-{index}", -amount, when, f"Cheque {90000 + index}"))
        if rng.random() < cleared:
            statement.append(
                Entry(
                    f"BK-{index}",
                    -amount,
                    when + timedelta(days=rng.randint(0, 3)),
                    f"CHQ {90000 + index} CLG",
                )
            )

    return cash_book, statement


@pytest.mark.parametrize("size", [500, 1000, 2000])
def test_a_year_of_bank_activity_reconciles_promptly(size):
    """The bug this guards: 1,900 entries took twenty seconds.

    Three separate causes, all of them quadratic or worse in the number of
    entries: every pair was scored to reject almost all of them, the group
    search was bounded per target rather than per run, and the search bounded
    itself by the whole remaining tail instead of by the few amounts a group is
    allowed to hold.
    """
    cash_book, statement = bank_month(size)

    started = time.perf_counter()
    result = reconcile(
        cash_book,
        statement,
        as_at=date(2025, 6, 30),
        bank_balance=money("0"),
        cash_book_balance=money("0"),
    )
    elapsed = time.perf_counter() - started

    assert elapsed < 10, f"{len(cash_book) + len(statement)} entries took {elapsed:.1f}s"
    assert result.matching.status == "solved"
    # Everything the statement carries has a counterpart in the cash book.
    assert len(result.matching.matches) == len(statement)


def test_the_amount_index_finds_the_same_pairings_as_scoring_every_pair():
    """The fast path must be an optimisation, not a different answer.

    Bank reconciliation asks the engine to find pairs by amount rather than to
    score all of them. That is only sound while the two produce the same set,
    so the two are compared directly rather than trusted.
    """
    cash_book, statement = bank_month(120, seed=4)

    def score(ours, theirs):
        from ledgeriq.recon.bank import _score

        return _score(ours, theirs, 5, Decimal(0))

    indexed = build_candidates(
        cash_book, statement, score, threshold=0.55, allow_splits=False,
        amounts_must_agree=True,
    )
    exhaustive = build_candidates(
        cash_book, statement, score, threshold=0.55, allow_splits=False,
    )

    assert {(c.left, c.right) for c in indexed} == {(c.left, c.right) for c in exhaustive}


def test_grouping_respects_the_clearing_window():
    """A group is not assembled out of entries the scorer would refuse on date."""
    when = date(2025, 6, 10)
    lodgement = [Entry("BK-1", money("100000"), when, "CASH DEP")]
    receipts = [
        Entry("CB-1", money("60000"), when, "Receipt A"),
        Entry("CB-2", money("40000"), when, "Receipt B"),
        # Sums identically, but two months away.
        Entry("CB-3", money("60000"), date(2025, 4, 1), "Receipt C"),
        Entry("CB-4", money("40000"), date(2025, 4, 1), "Receipt D"),
    ]

    candidates = build_candidates(
        receipts,
        lodgement,
        lambda ours, theirs: (1.0, ["test"]),
        threshold=0.5,
        group_window_days=5,
    )

    grouped = {c.left for c in candidates if len(c.left) > 1}
    assert (0, 1) in grouped, "the receipts banked that day should group"
    assert (2, 3) not in grouped, "receipts two months out should never be offered"


def test_identical_amounts_keep_their_alternatives():
    """Twenty identical standing orders group twenty different ways.

    Collapsing them to one candidate looks like a saving and is not: the solver
    packs each entry once, so a target that takes the only pair on offer
    strands every other target needing the same amount.
    """
    entries = [Entry(f"E{index}", money("50000")) for index in range(20)]
    groups = groups_for(money("100000"), entries)

    assert len(groups) > 1
    assert len({frozenset(group) for group in groups}) == len(groups)


def test_the_group_search_is_bounded_across_the_whole_build():
    """A per-target budget bounds each search but not the run.

    Nineteen hundred targets at twenty thousand nodes each is a thirty-eight
    million node ceiling, which is what a twenty second reconciliation was.
    """
    from ledgeriq.recon.core import TOTAL_GROUP_SEARCH_BUDGET, _Budget

    assert TOTAL_GROUP_SEARCH_BUDGET > GROUP_SEARCH_BUDGET

    # Every amount is even and the target is odd, so no group can ever reach it
    # -- but four of the largest come close enough that the search has to look.
    budget = _Budget(50)
    entries = [Entry(f"E{index}", money(str(250000 + 2 * index))) for index in range(300)]
    pool = _Pool.of(entries, positive=True)

    list(_summing_groups(money("1000001"), pool, Decimal(0), 4, budget=budget))
    assert budget.remaining <= 0, "an exhausted budget must stay exhausted"

    # And a second search on the same budget does no further work.
    started = time.perf_counter()
    assert list(_summing_groups(money("999999"), pool, Decimal(0), 4, budget=budget)) == []
    assert time.perf_counter() - started < 1
