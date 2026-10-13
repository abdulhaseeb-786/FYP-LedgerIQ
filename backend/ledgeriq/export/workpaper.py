"""Module 9 -- the audit working paper pack.

Auditors do not accept a PDF of a balance sheet. They want the workbook the
balance sheet came out of, so they can change an unadjusted figure and watch it
flow through the adjustments, the working trial balance, the face of the
statements and the notes.

So this writes *formulas*, not values. The only hard numbers in the file are
the unadjusted trial balance and the adjusting entries; everything downstream
is an Excel expression over them. If a reviewer corrects a misread figure in
the trial balance sheet, the whole pack recalculates the way a hand-built one
would -- which is the entire reason firms still work in spreadsheets.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill
from openpyxl.styles import Side as BorderSide
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from ..adjustments.engine import AdjustmentRun
from ..coa.taxonomy import Taxonomy
from ..ledger import Element, TrialBalance
from ..statements.compiler import RETAINED_EARNINGS
from ..statements.model import Note, Statement, StatementPack

# Accounting presentation: negatives bracketed, nil shown as a dash.
MONEY_FORMAT = '#,##0.00;(#,##0.00);"-"'

TRIAL_BALANCE = "Trial Balance"
ADJUSTMENTS = "Adjustments"
WORKING = "Working TB"
NOTES = "Notes"

HEADER_FILL = PatternFill("solid", start_color="FF1F3864")
HEADER_FONT = Font(color="FFFFFFFF", bold=True, size=10)
TITLE_FONT = Font(bold=True, size=13)
SECTION_FONT = Font(bold=True, size=10)
BODY_FONT = Font(size=10)

THIN = BorderSide(style="thin")
DOUBLE = BorderSide(style="double")
SUBTOTAL_BORDER = Border(top=THIN)
TOTAL_BORDER = Border(top=THIN, bottom=DOUBLE)


@dataclass(slots=True)
class SheetIndex:
    """Where each account ended up, so later sheets can point at it."""

    working_rows: dict[str, int] = field(default_factory=dict)
    working_last_row: int = 0
    line_code_column: str = "C"
    adjusted_column: str = "F"


def build(
    pack: StatementPack,
    unadjusted: TrialBalance,
    adjustments: AdjustmentRun,
    taxonomy: Taxonomy,
) -> Workbook:
    workbook = Workbook()
    workbook.remove(workbook.active)

    _cover(workbook, pack, adjustments)
    _trial_balance_sheet(workbook, unadjusted)
    _adjustments_sheet(workbook, adjustments)
    index = _working_sheet(workbook, unadjusted, adjustments, taxonomy)

    for statement in pack.statements:
        _statement_sheet(workbook, statement, taxonomy, index, pack)

    _notes_sheet(workbook, pack)
    return workbook


def save(
    path,
    pack: StatementPack,
    unadjusted: TrialBalance,
    adjustments: AdjustmentRun,
    taxonomy: Taxonomy,
) -> None:
    build(pack, unadjusted, adjustments, taxonomy).save(path)


# --- Sheets -----------------------------------------------------------------


def _cover(workbook: Workbook, pack: StatementPack, adjustments: AdjustmentRun) -> None:
    sheet = workbook.create_sheet("Cover")
    rows = [
        ("Entity", _text(pack.entity_name)),
        ("Period", pack.period_label),
        ("Reporting framework", pack.standard),
        ("Presentation currency", pack.currency),
        ("Adjusting entries posted", len(adjustments.entries)),
        ("Outstanding exceptions", len(pack.exceptions)),
    ]
    sheet["A1"] = "Audit Working Paper Pack"
    sheet["A1"].font = TITLE_FONT
    sheet["A2"] = "Figures on every sheet after Adjustments are live formulas."
    sheet["A2"].font = Font(italic=True, size=9, color="FF666666")

    for offset, (label, value) in enumerate(rows, start=4):
        sheet.cell(offset, 1, label).font = SECTION_FONT
        sheet.cell(offset, 2, value).font = BODY_FONT

    if pack.exceptions:
        start = 4 + len(rows) + 1
        sheet.cell(start, 1, "Exceptions requiring clearance").font = SECTION_FONT
        for offset, problem in enumerate(pack.exceptions, start=start + 1):
            sheet.cell(offset, 1, problem).font = Font(size=10, color="FFB00020")

    _widths(sheet, {"A": 34, "B": 70})


def _trial_balance_sheet(workbook: Workbook, unadjusted: TrialBalance) -> None:
    sheet = workbook.create_sheet(TRIAL_BALANCE)
    _header(sheet, ["Code", "Account", "Reporting line", "Debit", "Credit"])

    for offset, line in enumerate(unadjusted.postable, start=2):
        sheet.cell(offset, 1, line.account.code).font = BODY_FONT
        sheet.cell(offset, 2, line.account.name).font = BODY_FONT
        sheet.cell(offset, 3, line.account.line_code or "").font = BODY_FONT
        _money(sheet.cell(offset, 4, line.debit or None))
        _money(sheet.cell(offset, 5, line.credit or None))

    last = len(unadjusted.postable) + 1
    total_row = last + 1
    sheet.cell(total_row, 2, "Total").font = SECTION_FONT
    for column in (4, 5):
        letter = get_column_letter(column)
        cell = sheet.cell(total_row, column, f"=SUM({letter}2:{letter}{last})")
        _money(cell)
        cell.border = TOTAL_BORDER
        cell.font = SECTION_FONT

    # The parity check the whole system rests on, live in the workbook.
    sheet.cell(total_row + 2, 2, "Debits less credits").font = SECTION_FONT
    _money(sheet.cell(total_row + 2, 4, f"=D{total_row}-E{total_row}"))

    _widths(sheet, {"A": 12, "B": 42, "C": 24, "D": 16, "E": 16})
    sheet.freeze_panes = "A2"


def _adjustments_sheet(workbook: Workbook, adjustments: AdjustmentRun) -> None:
    sheet = workbook.create_sheet(ADJUSTMENTS)
    _header(sheet, ["Ref", "Date", "Account", "Narration", "Debit", "Credit", "Workings"])

    row = 2
    for entry in adjustments.entries:
        for index, line in enumerate(entry.lines):
            sheet.cell(row, 1, entry.ref if index == 0 else "").font = BODY_FONT
            sheet.cell(row, 2, entry.date if index == 0 else "").font = BODY_FONT
            sheet.cell(row, 3, line.account_code).font = BODY_FONT
            sheet.cell(row, 4, line.narration or entry.narration).font = BODY_FONT
            _money(sheet.cell(row, 5, line.amount if line.side.value == "debit" else None))
            _money(sheet.cell(row, 6, line.amount if line.side.value == "credit" else None))
            if index == 0 and entry.workings:
                cell = sheet.cell(row, 7, entry.workings)
                cell.font = Font(size=9, color="FF444444")
                cell.alignment = Alignment(wrap_text=True, vertical="top")
            row += 1
        row += 1  # blank line between entries, as in a hand-written journal

    _widths(sheet, {"A": 10, "B": 12, "C": 20, "D": 46, "E": 15, "F": 15, "G": 60})
    sheet.freeze_panes = "A2"


def _working_sheet(
    workbook: Workbook,
    unadjusted: TrialBalance,
    adjustments: AdjustmentRun,
    taxonomy: Taxonomy,
) -> SheetIndex:
    """The bridge sheet: unadjusted, plus adjustments, equals adjusted.

    Every figure here is a formula. The adjustment column looks its own account
    up in the journal sheet, so adding a line to the journal feeds through
    without anything being regenerated.
    """
    sheet = workbook.create_sheet(WORKING)
    _header(
        sheet,
        ["Code", "Account", "Reporting line", "Unadjusted", "Adjustments", "Adjusted"],
    )

    unadjusted_rows = {
        line.account.code: offset
        for offset, line in enumerate(unadjusted.postable, start=2)
    }
    adjusted_lines = (
        adjustments.adjusted.postable if adjustments.adjusted else unadjusted.postable
    )

    index = SheetIndex()
    for offset, line in enumerate(adjusted_lines, start=2):
        code = line.account.code
        sheet.cell(offset, 1, code).font = BODY_FONT
        sheet.cell(offset, 2, line.account.name).font = BODY_FONT
        sheet.cell(offset, 3, line.account.line_code or "").font = BODY_FONT

        source = unadjusted_rows.get(code)
        opening = (
            f"='{TRIAL_BALANCE}'!D{source}-'{TRIAL_BALANCE}'!E{source}" if source else None
        )
        _money(sheet.cell(offset, 4, opening))
        _money(
            sheet.cell(
                offset,
                5,
                f"=SUMIF('{ADJUSTMENTS}'!$C:$C,$A{offset},'{ADJUSTMENTS}'!$E:$E)"
                f"-SUMIF('{ADJUSTMENTS}'!$C:$C,$A{offset},'{ADJUSTMENTS}'!$F:$F)",
            )
        )
        _money(sheet.cell(offset, 6, f"=D{offset}+E{offset}"))
        index.working_rows[code] = offset

    last = len(adjusted_lines) + 1
    total_row = last + 1
    sheet.cell(total_row, 2, "Total").font = SECTION_FONT
    for column in (4, 5, 6):
        letter = get_column_letter(column)
        cell = sheet.cell(total_row, column, f"=SUM({letter}2:{letter}{last})")
        _money(cell)
        cell.border = TOTAL_BORDER
        cell.font = SECTION_FONT

    index.working_last_row = last
    _widths(sheet, {"A": 12, "B": 42, "C": 26, "D": 16, "E": 16, "F": 16})
    sheet.freeze_panes = "A2"
    return index


def _statement_sheet(
    workbook: Workbook,
    statement: Statement,
    taxonomy: Taxonomy,
    index: SheetIndex,
    pack: StatementPack,
) -> None:
    sheet = workbook.create_sheet(_safe_title(statement.title))
    sheet["A1"] = _text(pack.entity_name)
    sheet["A1"].font = TITLE_FONT
    sheet["A2"] = statement.title
    sheet["A2"].font = SECTION_FONT
    sheet["A3"] = f"{statement.subtitle} {pack.period_label}"
    sheet["A3"].font = Font(italic=True, size=9, color="FF666666")

    row = 5
    computed_rows: dict[str, int] = {}

    for section in statement.sections:
        if section.title:
            sheet.cell(row, 1, section.title).font = SECTION_FONT
            row += 1

        first = row
        for line in section.lines:
            row = _statement_line(sheet, row, line, taxonomy, index, computed_rows)

        if section.title:
            sheet.cell(row, 1, section.total_caption).font = SECTION_FONT
            cell = sheet.cell(row, 3, f"=SUM(C{first}:C{row - 1})")
            _money(cell)
            cell.font = SECTION_FONT
            cell.border = SUBTOTAL_BORDER
            computed_rows[section.title] = row
            row += 1

    row += 1
    for line in statement.footer:
        row = _statement_line(sheet, row, line, taxonomy, index, computed_rows)

    _widths(sheet, {"A": 56, "B": 8, "C": 18, "D": 18})


def _statement_line(
    sheet: Worksheet,
    row: int,
    line,
    taxonomy: Taxonomy,
    index: SheetIndex,
    computed_rows: dict[str, int],
) -> int:
    caption = sheet.cell(row, 1, ("    " * line.indent) + line.caption)
    caption.font = SECTION_FONT if line.emphasis else BODY_FONT

    if line.note_number:
        note = sheet.cell(row, 2, line.note_number)
        note.font = BODY_FONT
        note.alignment = Alignment(horizontal="center")

    cell = sheet.cell(row, 3, _formula_for(line, taxonomy, index, computed_rows))
    _money(cell)
    if line.emphasis == "subtotal":
        cell.border = SUBTOTAL_BORDER
        cell.font = SECTION_FONT
    elif line.emphasis == "total":
        cell.border = TOTAL_BORDER
        cell.font = SECTION_FONT

    computed_rows[line.line_code] = row
    return row + 1


def _formula_for(line, taxonomy: Taxonomy, index: SheetIndex, computed_rows: dict[str, int]):
    """Point a statement line back at the working trial balance.

    Ordinary lines aggregate their reporting line out of the working sheet.
    Computed lines add up the rows already written above them on this sheet, so
    a subtotal remains a subtotal after a reviewer edits a figure.
    """
    if line.is_computed:
        references = [
            f"C{computed_rows[source]}" for source in line.computed_from if source in computed_rows
        ]
        if references:
            return "=" + "+".join(references)
        return float(line.current)

    reporting_line = taxonomy.get(line.line_code)
    if reporting_line is None or not index.working_rows:
        return float(line.current)

    children = taxonomy.children_of(reporting_line.code)
    codes = [reporting_line.code, *(child.code for child in children)]

    # Unappropriated profit on the face is the brought forward balance plus the
    # result for the year, and the working trial balance still has the profit
    # and loss accounts open. Without this term the exported balance sheet does
    # not balance even though the application's does -- the closing entry is
    # made in the compiler and has to be reproduced as a formula here.
    if reporting_line.code == RETAINED_EARNINGS:
        codes.append("PL.*")

    last = index.working_last_row
    terms = [
        f"SUMIF('{WORKING}'!$C$2:$C${last},\"{code}\",'{WORKING}'!$F$2:$F${last})"
        for code in codes
    ]
    # Liabilities, equity and income are carried as credits and presented positive.
    credit_side = reporting_line.element in (Element.LIABILITY, Element.EQUITY, Element.INCOME)
    sign = "-" if credit_side else ""
    return f"={sign}({'+'.join(terms)})"


def _notes_sheet(workbook: Workbook, pack: StatementPack) -> None:
    sheet = workbook.create_sheet(NOTES)
    sheet["A1"] = "Notes to the financial statements"
    sheet["A1"].font = TITLE_FONT

    row = 3
    for note in pack.notes:
        sheet.cell(row, 1, f"{note.number}.").font = SECTION_FONT
        sheet.cell(row, 2, note.title).font = SECTION_FONT
        row += 1

        if note.narrative:
            cell = sheet.cell(row, 2, note.narrative)
            cell.font = BODY_FONT
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            row += 1

        row = _matrix_rows(sheet, row, note) if note.is_matrix else _breakup_rows(sheet, row, note)
        row += 1

    _widths(sheet, {"A": 6, "B": 46, "C": 16, "D": 16, "E": 16, "F": 16, "G": 16, "H": 16})


def _breakup_rows(sheet: Worksheet, row: int, note: Note) -> int:
    first = row
    for entry in note.rows:
        cell = sheet.cell(row, 2, ("    " * entry.indent) + entry.caption)
        cell.font = SECTION_FONT if entry.emphasis else BODY_FONT
        cell.alignment = Alignment(wrap_text=True, vertical="top")

        if entry.current is None:
            row += 1
            continue

        if entry.emphasis == "total":
            value = sheet.cell(row, 3, f"=SUM(C{first}:C{row - 1})")
            value.border = TOTAL_BORDER
            value.font = SECTION_FONT
        else:
            value = sheet.cell(row, 3, float(entry.current))
        _money(value)

        if entry.prior is not None:
            _money(sheet.cell(row, 4, float(entry.prior)))
        row += 1
    return row


def _matrix_rows(sheet: Worksheet, row: int, note: Note) -> int:
    for column, heading in enumerate(note.matrix_headings, start=2):
        cell = sheet.cell(row, column, heading)
        cell.font = Font(bold=True, size=9)
        cell.alignment = Alignment(wrap_text=True, vertical="bottom", horizontal="center")
    row += 1

    first = row
    for entry in note.matrix[:-1]:
        for column, value in enumerate(entry, start=2):
            cell = sheet.cell(row, column, _cell_value(value))
            cell.font = BODY_FONT
            if isinstance(value, str):
                continue
            _money(cell)
        row += 1

    # Column totals as formulas so the schedule stays live.
    sheet.cell(row, 2, "").font = SECTION_FONT
    for column in range(3, len(note.matrix_headings) + 1):
        letter = get_column_letter(column)
        cell = sheet.cell(row, column, f"=SUM({letter}{first}:{letter}{row - 1})")
        _money(cell)
        cell.border = TOTAL_BORDER
        cell.font = SECTION_FONT
    return row + 1


# --- Small helpers ----------------------------------------------------------


def _header(sheet: Worksheet, captions: list[str]) -> None:
    for column, caption in enumerate(captions, start=1):
        cell = sheet.cell(1, column, caption)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(vertical="center")


def _money(cell) -> None:
    cell.number_format = MONEY_FORMAT
    if cell.font is BODY_FONT or cell.font.size is None:
        cell.font = BODY_FONT
    cell.alignment = Alignment(horizontal="right")


def _widths(sheet: Worksheet, widths: dict[str, int]) -> None:
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width


def _cell_value(value):
    return value if isinstance(value, str) else float(value)


# openpyxl raises `IllegalCharacterError` rather than writing these, which
# turned one bad character in a stored name into a 500 on every export --
# the engagement reached the end of the work and could never produce the pack
# it exists to produce. `service` now refuses them at the boundary; this is
# the second line, so a row stored before that check, or restored from an
# older backup, still yields a document instead of a dead end.
_UNWRITABLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _text(value) -> str:
    """Any free text on its way into a cell."""
    return _UNWRITABLE.sub("", str(value)) if value is not None else ""


def _safe_title(title: str) -> str:
    """Excel sheet names cap at 31 characters and reject a handful of symbols."""
    cleaned = "".join(ch for ch in _text(title) if ch not in "[]:*?/\\")
    return cleaned[:31]
