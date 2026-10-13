import csv

import pytest

from ledgeriq.ingest import ingest
from ledgeriq.ingest.document import Document, Page, Word
from ledgeriq.ingest.tables import extract
from ledgeriq.ingest.trialbalance import is_subtotal
from ledgeriq.money import money

ROWS = [
    ["Code", "Account Description", "Debit", "Credit"],
    ["1010", "Cash In Hand - Head Office", "45,000.00", ""],
    ["1020", "MCB Bank Current A/C 0123", "", "88,000.00"],
    ["1050", "A/C Receivable - Local", "312,000.00", ""],
    ["1400", "Furniture & Fixt.", "180,000.00", ""],
    ["1450", "Accum. Depreciation - Furniture", "", "42,000.00"],
    ["2010", "Sundry Creditors", "", "205,000.00"],
    ["3010", "Paid Up Capital", "", "150,000.00"],
    ["4010", "Local Sales", "", "640,000.00"],
    ["5010", "Purchases", "410,000.00", ""],
    ["6010", "Elect. & Utilities", "38,000.00", ""],
    ["6020", "Auditors Remuneration", "25,000.00", ""],
    ["6030", "Rent Expense", "115,000.00", "-"],
    ["", "Total", "1,125,000.00", "1,125,000.00"],
]


def write_csv(path, rows=None):
    with path.open("w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows(rows or ROWS)
    return path


def corrupted(rows, description, column, value):
    out = [list(row) for row in rows]
    for row in out:
        if row[1] == description:
            row[column] = value
    return out


@pytest.fixture
def clean_csv(tmp_path):
    return write_csv(tmp_path / "tb.csv")


def test_columns_are_inferred_without_being_configured(clean_csv):
    result = ingest(clean_csv, period_label="FY2025")
    assert result.roles.code == 0
    assert result.roles.name == 1
    assert result.roles.debit == 2
    assert result.roles.credit == 3


def test_account_codes_are_not_mistaken_for_amounts(clean_csv):
    result = ingest(clean_csv, period_label="FY2025")
    codes = [line.account.code for line in result.trial_balance.postable]
    assert "1010" in codes
    assert "4010" in codes


def test_debit_and_credit_columns_become_a_signed_balance(clean_csv):
    result = ingest(clean_csv, period_label="FY2025")
    tb = result.trial_balance
    assert tb.by_code("1010").balance == money("45000")
    assert tb.by_code("1020").balance == money("-88000")


def test_accounting_dash_is_read_as_nil_not_as_a_missing_cell(clean_csv):
    result = ingest(clean_csv, period_label="FY2025")
    # Rent expense prints a dash in the credit column; the row must survive.
    assert result.trial_balance.by_code("6030").balance == money("115000")


def test_total_row_is_flagged_and_excluded_from_parity(clean_csv):
    result = ingest(clean_csv, period_label="FY2025")
    assert any(line.is_subtotal for line in result.trial_balance)
    assert result.trial_balance.parity_delta == 0


def test_a_clean_document_raises_no_violations(clean_csv):
    result = ingest(clean_csv, period_label="FY2025")
    assert result.violations == []
    assert result.escalations == []


def test_every_figure_keeps_a_reference_back_to_the_page(clean_csv):
    result = ingest(clean_csv, period_label="FY2025")
    for line in result.trial_balance.postable:
        assert line.source is not None
        assert line.source.page >= 1


def test_printed_totals_confine_the_suspects_to_one_side(tmp_path):
    # A debit is misread. The printed credit total still agrees, so no credit
    # row can be responsible and the localiser must not offer one.
    path = write_csv(
        tmp_path / "bad.csv", corrupted(ROWS, "A/C Receivable - Local", 2, "342,000.00")
    )
    result = ingest(path, period_label="FY2025")

    assert result.violations
    # The suspects are addressed by row position; map them back to account
    # codes, which is what the assertion is actually about.
    lines = result.trial_balance.lines
    suspects = {
        lines[int(key.split("#")[1])].account.code
        for key in result.plan.suspect_cells
        if "#" in key
    }
    assert "2010" not in suspects  # a creditor, on the credit side
    assert "1050" in suspects


def test_ambiguity_is_escalated_rather_than_guessed(tmp_path):
    path = write_csv(
        tmp_path / "bad.csv", corrupted(ROWS, "A/C Receivable - Local", 2, "342,000.00")
    )
    result = ingest(path, period_label="FY2025")

    assert result.plan.is_ambiguous
    assert result.needs_review
    assert "re-read all of them" in str(result.escalations[0])


def test_escalations_carry_the_crops_a_reviewer_needs(tmp_path):
    path = write_csv(
        tmp_path / "bad.csv", corrupted(ROWS, "A/C Receivable - Local", 2, "342,000.00")
    )
    result = ingest(path, period_label="FY2025")
    escalation = result.escalations[0]
    assert escalation.crops
    assert all(crop is not None for crop in escalation.crops)


def test_a_dropped_row_cannot_be_explained_by_corrections(tmp_path):
    # Remove a line but leave the printed totals intact: no single set of edits
    # to the surviving rows restores both sides.
    rows = [row for row in ROWS if row[1] != "Purchases"]
    path = write_csv(tmp_path / "short.csv", rows)
    result = ingest(path, period_label="FY2025")
    assert result.needs_review


def test_missing_files_are_reported_plainly(tmp_path):
    with pytest.raises(FileNotFoundError):
        ingest(tmp_path / "absent.csv")


@pytest.mark.parametrize(
    "label,expected",
    [
        ("Total", True),
        ("Sub Total - Current Assets", True),
        ("Balance carried forward", True),
        ("Total Quality Systems Limited", True),  # a known false positive
        ("Sundry Creditors", False),
    ],
)
def test_subtotal_detection(label, expected):
    assert is_subtotal(label) is expected


# --- Multi-page table stitching --------------------------------------------


def page_of(number, rows, x_offsets=(40, 120, 400)):
    page = Page(number=number, width=600, height=800)
    for index, cells in enumerate(rows):
        top = 60 + index * 20
        for cell, x in zip(cells, x_offsets):
            if not cell:
                continue
            page.words.append(Word(text=cell, bbox=(x, top, x + 50, top + 12)))
    return page


def document_of(*pages):
    document = Document(document_id="doc", source_path="synthetic", backend="test")
    document.pages.extend(pages)
    return document


def test_a_table_continuing_over_a_page_break_is_joined():
    header = ["Code", "Account", "Debit"]
    first = page_of(1, [header, ["1010", "Cash", "45,000"], ["1020", "Bank", "88,000"]])
    second = page_of(2, [["1050", "Debtors", "312,000"], ["1400", "Furniture", "180,000"]])

    tables = extract(document_of(first, second))
    assert len(tables) == 1
    assert tables[0].spans_pages
    assert len(tables[0].rows) == 4


def test_a_repeated_header_still_counts_as_a_continuation():
    header = ["Code", "Account", "Debit"]
    first = page_of(1, [header, ["1010", "Cash", "45,000"]])
    second = page_of(2, [header, ["1050", "Debtors", "312,000"]])

    tables = extract(document_of(first, second))
    assert len(tables) == 1
    assert len(tables[0].rows) == 2


def test_a_different_header_starts_a_new_table():
    first = page_of(1, [["Code", "Account", "Debit"], ["1010", "Cash", "45,000"]])
    second = page_of(2, [["Date", "Narration", "Amount"], ["01/07", "Opening", "45,000"]])

    tables = extract(document_of(first, second))
    assert len(tables) == 2


def test_misaligned_columns_are_not_treated_as_one_table():
    first = page_of(1, [["Code", "Account", "Debit"], ["1010", "Cash", "45,000"]])
    second = page_of(
        2, [["1050", "Debtors", "312,000"]], x_offsets=(40, 250, 520)
    )

    tables = extract(document_of(first, second))
    assert len(tables) == 2


def test_right_aligned_amount_columns_survive_gutter_detection():
    # Amount columns are right aligned, so their left edges are ragged. Column
    # detection has to work off the gaps, not off the left edges.
    page = Page(number=1, width=600, height=400)
    for index, (name, amount) in enumerate(
        [("Cash", "45,000.00"), ("Bank", "8.00"), ("Debtors", "312,000.00")]
    ):
        top = 40 + index * 20
        page.words.append(Word(text=name, bbox=(40, top, 40 + len(name) * 6, top + 12)))
        right = 500
        page.words.append(
            Word(text=amount, bbox=(right - len(amount) * 6, top, right, top + 12))
        )

    table = extract(document_of(page))[0]
    assert table.column_count == 2
    assert [row.text(1) for row in table.rows] == ["45,000.00", "8.00", "312,000.00"]


# --- Text encodings ----------------------------------------------------------


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252", "latin-1"])
def test_a_csv_is_read_in_any_encoding_safety_admits(tmp_path, encoding):
    """`safety` deliberately accepts Windows-1252, so the reader must too.

    Excel's own "CSV (Comma delimited)" writes the ANSI codepage, so a client
    name carrying an accent arrives as cp1252 constantly. Opening it as UTF-8
    and nothing else raised `UnicodeDecodeError` inside the reader, which
    reached the caller as a 500 -- the file safety had just accepted.
    """
    rows = [list(row) for row in ROWS]
    rows[1][1] = "Café Réunion Pvt"

    path = tmp_path / "tb.csv"
    with path.open("w", newline="", encoding=encoding) as handle:
        csv.writer(handle).writerows(rows)

    result = ingest(path, period_label="FY2025")
    names = [line.account.name for line in result.trial_balance.lines]
    assert "Café Réunion Pvt" in names


def test_a_csv_that_decodes_as_nothing_is_reported_not_raised(tmp_path):
    """The failure has to be a fact about the file, not an internal error."""
    from ledgeriq.errors import UnsupportedDocument

    path = tmp_path / "tb.csv"
    # A lone UTF-8 continuation byte, and 0x81 which cp1252 leaves undefined.
    path.write_bytes(b"Code,Name,Debit\n1010,\x81\xfe,5\n")

    with pytest.raises(UnsupportedDocument):
        ingest(path, period_label="FY2025")


# --- Choosing what to read out of a workbook ----------------------------------
#
# Found by running four real client files through the pipeline. The reader took
# `workbook.active` -- whichever tab was selected when the file was last saved
# in Excel. On a 29-sheet audit file that is a coincidence, not a choice, and it
# silently decided which year, which office and in one case which company the
# statements were compiled from. Nothing warned anybody.


def _workbook(path, sheets):
    """Build an .xlsx with named sheets, each a list of rows."""
    from openpyxl import Workbook

    book = Workbook()
    book.remove(book.active)
    for title, rows in sheets:
        sheet = book.create_sheet(title=title)
        for row in rows:
            sheet.append(row)
    book.save(path)
    return path


# Deliberately not three rows. The balance test needs a few figures in each
# money column before it will call a sheet a trial balance -- two numbers
# agreeing is a coincidence, eight agreeing is a trial balance -- so a fixture
# smaller than any real chart would be testing a path no real file takes.
TRIAL = [
    ("Particulars", "Debit", "Credit"),
    ("Cash at bank", 400, None),
    ("Trade debtors", 600, None),
    ("Stock in trade", 300, None),
    ("Plant and machinery", 700, None),
    ("Share capital", None, 900),
    ("Trade creditors", None, 500),
    ("Long term loan", None, 400),
    ("Retained earnings", None, 200),
]

# A grouping schedule: labels and figures on every row, so it looks like a
# ledger by row count alone -- but the numbers are note references and nothing
# in it balances.
GROUPING = [
    ("Note", "Account head", "Group"),
    (1, "Property, plant and equipment", "Non-current"),
    (2, "Trade debts", "Current"),
    (3, "Share capital", "Equity"),
    (4, "Revenue", "Income"),
    (5, "Cost of sales", "Expense"),
]


def test_the_sheet_that_balances_is_read_not_the_one_left_open(tmp_path):
    path = _workbook(tmp_path / "book.xlsx", [("Grouping", GROUPING), ("Trial Balance", TRIAL)])

    # Leave the workbook "open" on the wrong sheet, the way Excel saves it.
    from openpyxl import load_workbook

    book = load_workbook(path)
    book.active = book.sheetnames.index("Grouping")
    book.save(path)

    result = ingest(path, allow_vision=False)
    assert result.trial_balance.parity_delta == money("0")
    assert any("'Trial Balance'" in note for note in result.notes)


def test_a_combining_working_does_not_beat_the_trial_balance_on_size(tmp_path):
    # Two offices side by side plus an adjustments pair: it balances column-wise
    # and has more rows, so a "biggest ledger-looking sheet" rule picks it. It
    # is the wrong answer -- reading one debit column out of six produces a
    # trial balance that is out by the adjustments.
    combining = [("Account", "KHI Dr", "KHI Cr", "LHR Dr", "LHR Cr", "Adj Dr", "Adj Cr")]
    for n in range(12):
        combining.append((f"Account {n}", 100, 100, 50, 50, 5, 5))

    path = _workbook(tmp_path / "book.xlsx", [("Trial Combine", combining), ("Trial Balance", TRIAL)])
    result = ingest(path, allow_vision=False)

    assert any("'Trial Balance'" in note for note in result.notes)
    assert result.trial_balance.parity_delta == money("0")


def test_the_reader_says_which_sheets_it_did_not_read(tmp_path):
    path = _workbook(
        tmp_path / "book.xlsx",
        [("Trial Balance", TRIAL), ("Grouping", GROUPING), ("Notes", GROUPING)],
    )
    result = ingest(path, allow_vision=False)

    # Silence here is the failure mode: the user is entitled to know that two
    # thirds of their workbook was not looked at.
    note = " ".join(result.notes)
    assert "3 sheets" in note
    assert "'Grouping'" in note and "'Notes'" in note


def test_two_tables_side_by_side_are_not_read_as_one(tmp_path):
    # The worst outcome available: the account names of the left table against
    # the amounts of the right one. The rows look plausible and only the parity
    # check catches it, by which point the figures are already wrong.
    rows = [
        ("Sr", "Account Name", "Debit", "Credit", "tick", "Sr", "Account Name", "Debit", "Credit"),
        (1, "Cash at bank", 400, None, "c", 1, "Rent", 70, None),
        (2, "Trade debtors", 600, None, "d", 2, "Salaries", 130, None),
        (3, "Share capital", None, 1000, "c", 3, "Fee income", None, 200),
    ]
    path = _workbook(tmp_path / "book.xlsx", [("Sheet1", rows)])
    result = ingest(path, allow_vision=False)

    names = {line.account.name for line in result.trial_balance.lines}
    assert any("side by side" in note for note in result.notes)
    # Whichever block was chosen, it must be one of them and not a mixture.
    left, right = {"Cash at bank", "Trade debtors"}, {"Rent", "Salaries"}
    assert names & left == set() or names & right == set()


def test_a_named_sheet_is_read_and_not_second_guessed(tmp_path):
    # The picker's contract. The first version of this wiring tested
    # `hasattr(backend, "survey")`, which is a module function and not a
    # method, so the test was always false: an explicitly chosen sheet was
    # accepted by the API and then silently ignored.
    other = [
        ("Particulars", "Debit", "Credit"),
        ("Other account one", 20, None),
        ("Other account two", 20, None),
        ("Other account three", 20, None),
        ("Other equity", None, 25),
        ("Other creditors", None, 20),
        ("Other loan", None, 15),
    ]

    path = _workbook(tmp_path / "book.xlsx", [("Trial Balance", TRIAL), ("Second TB", other)])

    chosen = ingest(path, allow_vision=False, sheet="Second TB")
    names = {line.account.name for line in chosen.trial_balance.lines}
    assert any(name.startswith("Other account") for name in names)
    assert "Cash at bank" not in names

    # And an explicit choice is not warned about: the user has already been
    # shown what else the file contained.
    assert not chosen.notes


def test_every_trial_balance_in_the_workbook_is_offered(tmp_path):
    # Three figures a side, minimum, for the same reason as TRIAL above: two
    # totals agreeing is a coincidence, several agreeing is a trial balance.
    second = [
        ("Particulars", "Debit", "Credit"),
        ("Bank", 40, None),
        ("Debtors", 35, None),
        ("Stock", 25, None),
        ("Vehicles", 25, None),
        ("Capital", None, 50),
        ("Creditors", None, 45),
        ("Loan", None, 30),
    ]

    path = _workbook(
        tmp_path / "book.xlsx",
        [("Trial Balance", TRIAL), ("Second TB", second), ("Grouping", GROUPING)],
    )
    result = ingest(path, allow_vision=False)

    offered = {c.sheet for c in result.candidates}
    assert {"Trial Balance", "Second TB"} <= offered
    # The grouping schedule balances nothing and is not a trial balance.
    assert all(c.balanced or "trial" in c.sheet.lower() for c in result.candidates)
