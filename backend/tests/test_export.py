from openpyxl import load_workbook

from ledgeriq.export import build


def test_workbook_has_the_sheets_an_auditor_expects(workbook):
    assert "Cover" in workbook.sheetnames
    assert "Trial Balance" in workbook.sheetnames
    assert "Adjustments" in workbook.sheetnames
    assert "Working TB" in workbook.sheetnames
    assert "Notes" in workbook.sheetnames


def test_working_trial_balance_is_formulas_not_values(workbook):
    sheet = workbook["Working TB"]
    unadjusted = sheet["D2"].value
    adjustments = sheet["E2"].value
    adjusted = sheet["F2"].value

    assert str(unadjusted).startswith("='Trial Balance'!")
    assert "SUMIF" in str(adjustments)
    assert adjusted == "=D2+E2"


def test_statement_lines_point_back_at_the_working_sheet(workbook):
    sheet = workbook["Statement of Financial Position"]
    formulas = [
        cell.value
        for row in sheet.iter_rows(min_col=3, max_col=3)
        for cell in row
        if isinstance(cell.value, str) and cell.value.startswith("=")
    ]
    assert formulas
    assert any("Working TB" in formula for formula in formulas)


def test_subtotals_reference_the_rows_above_them(workbook):
    sheet = workbook["Statement of Profit or Loss"]
    formulas = [
        cell.value
        for row in sheet.iter_rows(min_col=3, max_col=3)
        for cell in row
        if isinstance(cell.value, str) and cell.value.startswith("=C")
    ]
    assert formulas, "computed lines should add up cells on their own sheet"


def test_trial_balance_carries_a_live_parity_check(workbook):
    sheet = workbook["Trial Balance"]
    formulas = [
        cell.value
        for row in sheet.iter_rows(min_col=4, max_col=4)
        for cell in row
        if isinstance(cell.value, str) and cell.value.startswith("=D")
    ]
    assert any("-E" in formula for formula in formulas)


def test_amounts_use_accounting_number_format(workbook):
    sheet = workbook["Working TB"]
    assert sheet["F2"].number_format == '#,##0.00;(#,##0.00);"-"'


def test_exceptions_are_surfaced_on_the_cover(
    pack_with_exception, unadjusted, adjustment_run, taxonomy
):
    workbook = build(pack_with_exception, unadjusted, adjustment_run, taxonomy)
    values = [cell.value for row in workbook["Cover"].iter_rows() for cell in row]
    assert any(isinstance(v, str) and "Exceptions requiring clearance" in v for v in values)


def test_the_exported_balance_sheet_closes_profit_to_equity(workbook):
    """The workbook has to balance in Excel, not only in the application.

    The working trial balance still has the profit and loss accounts open, so
    the unappropriated profit line must pick up the result for the year as
    well as the brought forward balance.
    """
    sheet = workbook["Statement of Financial Position"]
    formulas = [
        cell.value
        for row in sheet.iter_rows(min_col=3, max_col=3)
        for cell in row
        if isinstance(cell.value, str) and "BS.EQ.RETAINED" in cell.value
    ]
    assert formulas, "the balance sheet should carry an unappropriated profit line"
    assert '"PL.*"' in formulas[0]


def test_workbook_round_trips_through_disk(workbook, tmp_path):
    path = tmp_path / "pack.xlsx"
    workbook.save(path)
    reopened = load_workbook(path)
    assert reopened.sheetnames == workbook.sheetnames
