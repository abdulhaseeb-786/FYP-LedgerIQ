
import pytest

from ledgeriq.ledger import entry
from ledgeriq.money import money
from ledgeriq.verify import apply_repairs, cell_key, check, from_trial_balance, localise
from ledgeriq.verify.localize import explain

from .conftest import build_trial_balance


def model_for(**overrides):
    return from_trial_balance(build_trial_balance(**overrides))


def test_clean_trial_balance_raises_no_violations(trial_balance):
    model = from_trial_balance(trial_balance)
    assert trial_balance.parity_delta == 0
    assert model.check() == []
    assert model.is_clean


def test_subtotal_rows_are_excluded_from_parity(trial_balance):
    # 1299 is printed on the document but must not be added to the totals,
    # otherwise every trial balance with subtotals would fail parity.
    assert trial_balance.total_debits == money("381000.00")
    assert len(trial_balance.postable) == len(trial_balance) - 1


def test_localiser_pins_the_guilty_cell_when_a_subtotal_disagrees():
    # Trade debtors misread as 34,000; the printed subtotal still says 234,000.
    plan = localise(*_unpack(model_for(**{"1200": "34000.00"})))

    assert plan.status == "solved"
    assert plan.best.size == 1
    # Row 1 is trade debtors in the SIMPLE fixture.
    assert plan.best.repairs[0].cell_key == cell_key(1)
    assert plan.best.repairs[0].new_value == money("84000.00")
    assert plan.best.plausibility > 0.9


def test_localiser_reports_ambiguity_rather_than_guessing():
    # Both the detail line and the subtotal were misread consistently, so parity
    # is the only failing constraint and several cells explain it equally well.
    plan = localise(*_unpack(model_for(**{"1200": "34000.00", "1299": "184000.00"})))

    assert plan.is_ambiguous
    assert len(plan.diagnoses) > 1
    assert all(d.size == 1 for d in plan.diagnoses)


def test_repairs_restore_every_invariant():
    model = model_for(**{"1200": "34000.00"})
    plan = localise(model.cells, model.invariants)

    patched = apply_repairs(model.cells, plan.repairs)
    assert check(patched, model.invariants) == []


def test_locked_cells_are_never_blamed():
    model = model_for(**{"1200": "34000.00"})
    model.cells[cell_key(1)].locked = True

    plan = localise(model.cells, model.invariants)
    assert all(cell_key(1) not in d.cells for d in plan.diagnoses)


def test_low_confidence_cells_are_blamed_first():
    model = model_for(**{"1200": "34000.00", "1299": "184000.00"})
    for cell in model.cells.values():
        cell.confidence = 1.0
    # Row 6 is cost of sales in the SIMPLE fixture.
    model.cells[cell_key(6)].confidence = 0.2

    plan = localise(model.cells, model.invariants)
    cheapest = min(plan.diagnoses, key=lambda d: d.blame_cost)
    assert cheapest.cells == frozenset({cell_key(6)})


@pytest.mark.parametrize(
    "old,new,fragment",
    [
        ("84000.00", "34000.00", "single digit"),
        ("-100.00", "100.00", "sign flipped"),
        ("12.00", "21.00", "transposed"),
        ("1200.00", "12000.00", "dropped"),
    ],
)
def test_explanations_name_the_scanning_error(old, new, fragment):
    text, plausibility = explain(money(old), money(new))
    assert fragment in text
    assert plausibility > 0.5


def test_journal_entries_must_balance():
    with pytest.raises(ValueError, match="out by"):
        entry(
            "AJE-1",
            "2025-06-30",
            "unbalanced",
            [("5100", "debit", "100"), ("1520", "credit", "90")],
        )


def test_balanced_journal_entry_reports_its_movements():
    aje = entry(
        "AJE-1",
        "2025-06-30",
        "Depreciation for the year",
        [("5100", "debit", "12000"), ("1520", "credit", "12000")],
    )
    assert aje.amount == money("12000.00")
    assert aje.movement_on("1520") == money("-12000.00")


def _unpack(model):
    return model.cells, model.invariants
