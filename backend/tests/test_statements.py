from datetime import date
from decimal import Decimal

import pytest

from ledgeriq.adjustments import DepreciationMethod, FixedAsset, depreciate
from ledgeriq.coa import LexicalMatcher, normalise
from ledgeriq.ledger import Account, TrialBalance, TrialBalanceLine
from ledgeriq.money import money
from ledgeriq.statements import EntityProfile, attach_notes, compile_pack, invariants_for

from .conftest import ASSETS, YEAR_END, YEAR_START


def test_balance_sheet_balances_once_profit_is_closed_to_equity(pack):
    balance_sheet = pack.statement("balance_sheet")
    assets = balance_sheet.line("COMPUTED.TOTAL_ASSETS").current
    funding = balance_sheet.line("COMPUTED.TOTAL_EQUITY_AND_LIABILITIES").current
    assert assets == funding


def test_accounting_equation_is_checkable_as_an_invariant(pack):
    assert invariants_for(pack).is_clean


def test_pack_is_issuable_when_nothing_is_outstanding(pack):
    assert pack.is_issuable
    assert pack.exceptions == []


def test_unmapped_accounts_block_issue(taxonomy):
    tb = TrialBalance(period_label="FY2025")
    tb.lines.append(TrialBalanceLine(Account("9999", "Mystery balance"), money("1000")))
    tb.lines.append(TrialBalanceLine(Account("1010", "Cash At Bank"), money("-1000")))
    classified = normalise(tb, taxonomy=taxonomy, matcher=LexicalMatcher(taxonomy)).trial_balance

    compiled = compile_pack(classified, taxonomy, entity_name="Test Limited")
    assert not compiled.is_issuable
    assert any("not mapped" in problem for problem in compiled.exceptions)


def test_profit_and_loss_subtotals_are_struck_in_the_right_places(pack):
    captions = [line.caption for line in pack.statement("profit_and_loss").all_lines()]
    assert captions.index("Gross profit") > captions.index("Cost of sales")
    assert captions.index("Profit before taxation") < captions.index("Taxation")
    assert captions.index("Profit for the year") > captions.index("Taxation")


def test_subtotals_survive_a_chart_with_no_finance_cost(pack):
    # The break is anchored on presentation order, not on the finance cost line
    # existing, so it must still appear in the right place.
    profit_and_loss = pack.statement("profit_and_loss")
    assert profit_and_loss.line("PL.FINANCE_COST") is None
    assert profit_and_loss.line("COMPUTED.PROFIT_BEFORE_TAXATION") is not None


def test_gross_profit_is_revenue_less_cost_of_sales(pack):
    profit_and_loss = pack.statement("profit_and_loss")
    revenue = profit_and_loss.line("PL.REVENUE").current
    cost = profit_and_loss.line("PL.COST_OF_SALES").current
    assert profit_and_loss.line("COMPUTED.GROSS_PROFIT").current == revenue - cost


def test_changes_in_equity_closes_to_the_balance_sheet_figure(pack):
    equity = pack.statement("changes_in_equity").line("COMPUTED.CLOSING_EQUITY").current
    balance_sheet_equity = next(
        section.total
        for section in pack.statement("balance_sheet").sections
        if section.title == "Share capital and reserves"
    )
    assert equity == balance_sheet_equity


def test_profit_for_the_year_carries_into_equity(pack):
    profit = pack.statement("profit_and_loss").line("COMPUTED.PROFIT_FOR_THE_YEAR").current
    movement = pack.statement("changes_in_equity").line("EQUITY.PROFIT_FOR_THE_YEAR").current
    assert profit == movement


def test_accumulated_depreciation_is_netted_into_the_asset_caption(pack):
    balance_sheet = pack.statement("balance_sheet")
    assert balance_sheet.line("BS.NCA.ACC_DEP") is None
    # Cost 3,200,000 less accumulated depreciation, so well below cost.
    assert balance_sheet.line("BS.NCA.PPE").current < money("3200000")


def test_notes_open_with_the_standard_preamble(pack):
    assert [note.number for note in pack.notes[:3]] == [1, 2, 3]
    assert pack.notes[0].title == "Status and nature of business"
    assert "Companies Act, 2017" in pack.notes[0].narrative


def test_note_numbers_are_sequential_and_unique(pack):
    numbers = [note.number for note in pack.notes]
    assert numbers == sorted(numbers)
    assert len(numbers) == len(set(numbers))


def test_every_note_reference_on_the_face_resolves(pack):
    referenced = {
        line.note_number
        for statement in pack.statements
        for line in statement.all_lines()
        if line.note_number
    }
    assert referenced
    for number in referenced:
        assert pack.note(number) is not None


def test_the_fixed_asset_note_uses_the_prescribed_column_layout(pack):
    note = pack.note_for("BS.NCA.PPE")
    assert note.is_matrix
    assert "Charge for the year" in note.matrix_headings
    assert "Written down value" in note.matrix_headings
    # One row per category plus the total row.
    assert len(note.matrix) == 3


def test_fixed_asset_note_columns_reconcile(pack):
    note = pack.note_for("BS.NCA.PPE")
    total_row = note.matrix[-1]
    _, opening_cost, additions, disposals, closing_cost = total_row[:5]
    assert closing_cost == opening_cost + additions - disposals


def test_fixed_asset_note_agrees_with_the_balance_sheet(pack):
    note = pack.note_for("BS.NCA.PPE")
    written_down_value = note.matrix[-1][9]
    assert written_down_value == pack.statement("balance_sheet").line("BS.NCA.PPE").current


def test_a_note_that_disagrees_with_the_face_is_reported(adjusted, taxonomy):
    # An asset sitting in the register that was never capitalised in the ledger
    # is the classic cause. The pack must refuse to issue rather than pick one.
    orphan = ASSETS + [
        FixedAsset(
            "FA-9",
            "Uncapitalised machine",
            "Plant and machinery",
            money("750000"),
            date(2024, 8, 1),
            DepreciationMethod.STRAIGHT_LINE,
            Decimal("10"),
        )
    ]
    compiled = compile_pack(adjusted, taxonomy, entity_name="Alpha Corporation (Private) Limited")
    compiled = attach_notes(
        compiled,
        adjusted,
        taxonomy,
        entity=EntityProfile(name="Alpha Corporation (Private) Limited"),
        depreciation=depreciate(orphan, YEAR_START, YEAR_END),
    )
    assert not compiled.is_issuable
    assert any("Property, plant and equipment" in problem for problem in compiled.exceptions)


def test_equity_movements_do_not_inherit_note_references(pack):
    for line in pack.statement("changes_in_equity").all_lines():
        assert line.note_number is None


def test_breakup_notes_total_to_their_face_value(pack):
    for note in pack.notes:
        if note.is_matrix or not note.line_codes:
            continue
        face = pack.statement("balance_sheet").line(note.line_codes[0])
        if face is None:
            continue
        assert note.rows[-1].current == face.current


def test_the_face_of_a_statement_is_dated(adjusted, taxonomy):
    """"As at" on its own does not tell a reader which year they are holding.

    The heading is part of the deliverable, not chrome: a statement filed with
    an undated heading is wrong, not merely terse.
    """
    compiled = compile_pack(
        adjusted, taxonomy, entity_name="Test Limited", period_end="2025-06-30"
    )
    headings = {statement.key: statement.subtitle for statement in compiled.statements}
    assert headings["balance_sheet"] == "As at 30 June 2025"
    assert headings["profit_and_loss"] == "For the year ended 30 June 2025"


@pytest.mark.parametrize("bad", ["", None, "not-a-date", "2025-13-40"])
def test_an_unusable_period_leaves_the_heading_undated_rather_than_wrong(
    adjusted, taxonomy, bad
):
    """A wrong date on the face of a statement is worse than a missing one."""
    compiled = compile_pack(adjusted, taxonomy, entity_name="Test Limited", period_end=bad)
    assert compiled.statement("balance_sheet").subtitle == "As at"
