"""Reading .xlsx and .csv trial balances.

Synthetic geometry is assigned to every cell so a spreadsheet flows through the
same table reconstruction and cell-addressing machinery as a scan. A reviewer
clicking a figure that came from row 14 column C gets the same behaviour as one
clicking a figure that came from a photograph -- the highlight lands on a grid
reference rather than on pixels, but nothing downstream has to know that.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook

from ...errors import UnsupportedDocument
from ..document import Document, Page, Word
from ..tables import GUTTER_RATIO

# Nominal cell geometry. Only the ordering and grouping matter, but the numbers
# have to satisfy one constraint or column detection silently merges columns.
#
# The gutter finder treats a gap as a column separator when it exceeds
# GUTTER_RATIO times the median painted word width. The median can be as large
# as MAX_TEXT_WIDTH on a sheet of long descriptions, so the gutter left between
# columns must exceed MAX_TEXT_WIDTH * GUTTER_RATIO:
#
#     CELL_WIDTH - MAX_TEXT_WIDTH  >  MAX_TEXT_WIDTH * GUTTER_RATIO
#
# The values below leave a wide margin. Getting this wrong does not fail
# loudly: two amount columns merge into one, the trial balance reads as
# unusable, and nothing says why. The assertion below keeps it honest.
CELL_WIDTH = 160.0
MAX_TEXT_WIDTH = 60.0
CHAR_WIDTH = 6.0
ROW_HEIGHT = 16.0
PAGE_WIDTH = 3200.0

# A spreadsheet has no pages. Splitting one into synthetic pages meant the
# continuation logic then had to stitch it back together, and it could not
# always do so: column gutters are derived from the text actually present, so
# two pages of a sheet with different content produce slightly different
# geometry and fail the alignment test. The result was a header on page one and
# unmappable fragments after it. One sheet is one page; row counts are bounded
# by the upload size limit and by the row limits in the service layer.
ROWS_PER_SHEET = 1_000_000

# Bounds on sheet scoring. A workbook can carry thirty sheets and this runs on
# every upload, so each is sampled rather than read whole; a trial balance
# declares itself well inside this many rows.
MAX_SCORED_ROWS = 2_000
MIN_FIGURES_PER_COLUMN = 3
# Fewer ledger rows than this and it is a summary, not a trial balance.
MIN_LEDGER_ROWS = 5
# How far down to look for a heading row before giving up.
HEADER_SEARCH_ROWS = 15

assert CELL_WIDTH - MAX_TEXT_WIDTH > MAX_TEXT_WIDTH * GUTTER_RATIO, (
    "synthetic column pitch is too narrow for the gutter detector"
)


@dataclass(frozen=True, slots=True)
class SheetCandidate:
    """One trial balance found in a workbook, described well enough to choose.

    A workbook is not always one document. Three sheets can be three different
    companies, or the same company across two years, and only the person who
    prepared it knows which. Picking one and warning about the rest is honest
    but unhelpful -- so every candidate is described, with the figures that let
    a reviewer tell them apart at a glance, and the choice is theirs.
    """

    sheet: str
    heading: str
    rows: int
    debits: float
    credits: float
    balanced: bool

    @property
    def describes(self) -> str:
        return self.heading or self.sheet


def survey(path: Path) -> list[SheetCandidate]:
    """Every sheet in a workbook that looks like a trial balance."""
    if path.suffix.lower() == ".csv":
        return []

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        found: list[SheetCandidate] = []
        for worksheet in workbook.worksheets:
            if not (worksheet.max_row and worksheet.max_column):
                continue
            balanced, simple, rows = _sheet_score(worksheet)
            if rows < MIN_LEDGER_ROWS or not simple:
                continue

            heading = _heading(worksheet)
            described = f"{worksheet.title} {heading}".lower()

            # An adjusting-entries schedule balances by construction and is not
            # a trial balance; offering one invites somebody to compile
            # statements out of the journals.
            if "adj" in described:
                continue

            # A sheet that does not balance is only worth offering if it says
            # it is a trial balance -- that is the case this product exists
            # for. Otherwise it is a cash flow, a note or a grouping schedule
            # that happens to have a label and a figure on every row, and
            # putting it in the picker is noise a user has to rule out.
            if not balanced and "trial" not in described:
                continue
            sums, counts, _ = _column_totals(worksheet)
            money = sorted(
                (i for i, n in counts.items() if n >= MIN_FIGURES_PER_COLUMN),
                key=lambda i: abs(sums[i]),
                reverse=True,
            )[:2]
            totals = sorted((abs(sums[i]) for i in money), reverse=True)
            found.append(
                SheetCandidate(
                    sheet=worksheet.title,
                    heading=heading,
                    rows=rows,
                    debits=totals[0] if totals else 0.0,
                    credits=totals[1] if len(totals) > 1 else 0.0,
                    balanced=balanced,
                )
            )
        # Best first, so a picker that shows five of eight shows the five worth
        # looking at. A sheet that balances is almost certainly a trial
        # balance; one named for it and out of balance is the case this whole
        # product exists for, so it ranks above a cash flow that happens to
        # have two money columns.
        found.sort(
            key=lambda c: (c.balanced, "trial" in c.sheet.lower(), c.rows),
            reverse=True,
        )
        return found
    finally:
        workbook.close()


def _heading(worksheet) -> str:
    """The title the preparer wrote above the table.

    This is what tells a reviewer that Sheet3 is ABC (Private) Limited and
    Sheet1 is something else entirely. Without it a picker offers three rows
    called Sheet1, Sheet2 and Sheet3, which is no better than guessing.
    """
    words: list[str] = []
    for row in worksheet.iter_rows(max_row=HEADER_SEARCH_ROWS, values_only=True):
        for value in row:
            if isinstance(value, str) and value.strip() and not _numeric(value):
                text = " ".join(value.split())
                # Column headings are not a title.
                if text.lower() in _COLUMN_WORDS:
                    return " — ".join(words[:3])
                words.append(text)
        if len(words) >= 3:
            break
    return " — ".join(words[:3])


_COLUMN_WORDS = {
    "s.no", "s. no.", "sr no", "sr. no.", "sno", "particulars", "description",
    "account name", "account head", "account", "debit", "credit", "note no.",
}


class SpreadsheetBackend:
    name = "spreadsheet"
    # A workbook has sheets to choose between; a PDF and a scan do not.
    supports_sheets = True

    def can_read(self, path: Path) -> bool:
        return path.suffix.lower() in (".xlsx", ".xlsm", ".csv")

    def read(self, path: Path, document_id: str, sheet: str | None = None) -> Document:
        notes: list[str] = []
        rows = (
            _csv_rows(path)
            if path.suffix.lower() == ".csv"
            else _workbook_rows(path, notes, sheet)
        )
        document = Document(
            document_id=document_id, source_path=str(path), backend=self.name, notes=notes
        )

        page = _new_page(1)
        for index, values in enumerate(rows):
            if index >= ROWS_PER_SHEET:
                break
            top = index * ROW_HEIGHT
            for column, value in enumerate(values):
                text = str(value).strip() if value is not None else ""
                if not text:
                    continue
                left = column * CELL_WIDTH
                painted = min(len(text) * CHAR_WIDTH, MAX_TEXT_WIDTH)
                page.words.append(
                    Word(
                        text=text,
                        bbox=(left, top, left + painted, top + ROW_HEIGHT),
                        confidence=1.0,
                    )
                )

        page.height = max((word.bottom for word in page.words), default=ROW_HEIGHT)
        document.pages.append(page)
        return document


def _new_page(number: int) -> Page:
    return Page(number=number, width=PAGE_WIDTH, height=0.0, rasterised=False)


def _as_number(value) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    cleaned = (
        str(value).strip().replace(",", "").replace("(", "-").replace(")", "").replace("%", "")
    )
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def _numeric(value) -> bool:
    """A figure, not a label. Strings are included: Excel stores plenty of
    amounts as text, and a sheet of text amounts is still a trial balance."""
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return True
    if not isinstance(value, str):
        return False
    cleaned = value.strip().replace(",", "").replace("(", "-").replace(")", "").replace("%", "")
    if not cleaned or cleaned in {"-", "."}:
        return False
    try:
        float(cleaned)
    except ValueError:
        return False
    return True


def _column_totals(worksheet) -> tuple[dict[int, float], dict[int, int], int]:
    """Per-column sums, how many figures each holds, and the ledger row count."""
    sums: dict[int, float] = {}
    counts: dict[int, int] = {}
    ledger_rows = 0

    for row in worksheet.iter_rows(max_row=MAX_SCORED_ROWS, values_only=True):
        figures = [(i, _as_number(v)) for i, v in enumerate(row) if _numeric(v)]
        labelled = any(isinstance(v, str) and v.strip() and not _numeric(v) for v in row)
        if labelled and figures:
            ledger_rows += 1
        for index, value in figures:
            sums[index] = sums.get(index, 0.0) + value
            counts[index] = counts.get(index, 0) + 1

    return sums, counts, ledger_rows


def _sheet_score(worksheet) -> tuple[bool, bool, int]:
    """Does this sheet look like a trial balance, and how much of one is it?

    The first version of this counted rows carrying a label and a figure. That
    is the shape of a ledger row, but it is also the shape of a grouping
    schedule, a depreciation working and a note -- and on real files it chose a
    312-row combined worksheet over the 16-row trial balance beside it, and a
    'Grouping of Financials' tab over the actual trial balance. Bigger is not
    the same as right.

    So the primary test is the defining property of the thing being looked for:
    **a trial balance balances.** Two columns of figures whose totals agree is
    a signal no cover page, policy note or grouping schedule produces by
    accident. Row count only breaks ties between sheets that both balance.
    """
    sums, counts, ledger_rows = _column_totals(worksheet)

    columns = [i for i, n in counts.items() if n >= MIN_FIGURES_PER_COLUMN]
    balanced = False
    for a in columns:
        for b in columns:
            if a >= b or not sums[a]:
                continue
            # Relative tolerance: these are rupee totals in the billions, and
            # an exact float comparison would fail on rounding alone.
            if abs(sums[a] - sums[b]) <= max(1.0, abs(sums[a]) * 1e-9):
                balanced = True
                break
        if balanced:
            break

    # A trial balance carries two money columns -- debit and credit -- or one
    # net column. A sheet with six or eight is a combining working paper: two
    # offices, an adjustments pair and a final pair side by side. Both balance,
    # so parity alone cannot separate them, and on a real 29-sheet audit file
    # the combining sheet is larger and would win every size tie-break. It is
    # also the wrong answer: reading one debit column out of eight produces a
    # trial balance that is out by the adjustments.
    return balanced, len(columns) <= 3, ledger_rows


def _pick_sheet(workbook):
    """Choose the sheet to read, and say so.

    This used to be `workbook.active` -- whichever tab happened to be selected
    when the file was last saved in Excel. On a 29-sheet audit file that is not
    a choice, it is a coincidence, and it silently decided which year, which
    office, and in one real case which *company* the statements were compiled
    from. Nothing warned anybody.

    So the sheet is chosen on what it contains, with the file's own active
    sheet kept only as a tie-break, and the decision is always reported.
    """
    sheets = [ws for ws in workbook.worksheets if ws.max_row and ws.max_column]
    if not sheets:
        return workbook.active, []

    active = workbook.active
    scored = []
    for ws in sheets:
        balanced, simple, rows = _sheet_score(ws)
        # Named for what we are looking for, and not an adjustments working.
        title = (ws.title or "").lower()
        named = "trial" in title and "adj" not in title
        scored.append((balanced, simple, named, rows, ws is active, ws))

    # Balances, then is shaped like a trial balance rather than a combining
    # working, then named for one, then size -- and only then whatever the file
    # happened to be left open on, which is now the last word rather than the
    # only one.
    scored.sort(key=lambda e: (e[0], e[1], e[2], e[3], e[4]), reverse=True)
    return scored[0][5], [ws.title for *_, ws in scored[1:]]


def _blocks(sample: list[tuple]) -> list[tuple[int, int]]:
    """Column ranges separated by a wholly empty column.

    People put two trial balances side by side on one sheet, with a blank
    column between them. Read as a single grid that produces the worst possible
    outcome: the account names of the left table against the amounts of the
    right one, which is not a failure anybody can see -- the rows look
    plausible and only the parity check catches it, by which point the figures
    are already wrong.
    """
    width = max((len(row) for row in sample), default=0)
    populated = [
        any(
            index < len(row) and row[index] is not None and str(row[index]).strip()
            for row in sample
        )
        for index in range(width)
    ]

    ranges: list[tuple[int, int]] = []
    start: int | None = None
    for index, filled in enumerate(populated):
        if filled and start is None:
            start = index
        elif not filled and start is not None:
            ranges.append((start, index))
            start = None
    if start is not None:
        ranges.append((start, width))

    if len(ranges) > 1:
        return ranges

    # No empty separator, which is the common case: the gutter between two
    # pasted tables usually carries a tick column or a stray flag. A repeated
    # heading is the better signal and needs no gap at all -- one table does
    # not have two columns called "Account Name".
    split = _repeated_heading(sample, width)
    if split:
        lo = ranges[0][0] if ranges else 0
        hi = ranges[0][1] if ranges else width
        if lo < split < hi:
            return [(lo, split), (split, hi)]
    return ranges


def _repeated_heading(sample: list[tuple], width: int) -> int | None:
    """Where a heading row starts saying itself again."""
    for row in sample[:HEADER_SEARCH_ROWS]:
        seen: dict[str, int] = {}
        for index in range(min(width, len(row))):
            value = row[index]
            if not isinstance(value, str):
                continue
            label = " ".join(value.split()).lower()
            # Short tokens repeat innocently ("no", "c", "d"); headings do not.
            if len(label) < 4 or _numeric(value):
                continue
            if label in seen:
                return index
            seen[label] = index
    return None


def _score_block(sample: list[tuple], span: tuple[int, int]) -> tuple[bool, bool, int]:
    """The sheet score, applied to one column range of it."""
    lo, hi = span
    sums: dict[int, float] = {}
    counts: dict[int, int] = {}
    ledger_rows = 0

    for row in sample:
        cells = row[lo:hi]
        figures = [(i, _as_number(v)) for i, v in enumerate(cells) if _numeric(v)]
        labelled = any(isinstance(v, str) and v.strip() and not _numeric(v) for v in cells)
        if labelled and figures:
            ledger_rows += 1
        for index, value in figures:
            sums[index] = sums.get(index, 0.0) + value
            counts[index] = counts.get(index, 0) + 1

    columns = [i for i, n in counts.items() if n >= MIN_FIGURES_PER_COLUMN]
    balanced = any(
        a < b and sums[a] and abs(sums[a] - sums[b]) <= max(1.0, abs(sums[a]) * 1e-9)
        for a in columns
        for b in columns
    )
    return balanced, len(columns) <= 3, ledger_rows


def _pick_block(sample: list[tuple], notes: list[str]) -> tuple[int, int] | None:
    """Choose one of several side-by-side tables, if there are several."""
    spans = _blocks(sample)
    # One block, or a block plus stray annotation columns, is the normal case.
    substantial = [span for span in spans if _score_block(sample, span)[2] >= 3]
    if len(substantial) < 2:
        return None

    ranked = sorted(substantial, key=lambda span: _score_block(sample, span), reverse=True)
    chosen = ranked[0]
    notes.append(
        f"This sheet holds {len(substantial)} tables side by side. Columns "
        f"{_letter(chosen[0])}–{_letter(chosen[1] - 1)} were read and the rest were not. "
        "Put each table on its own sheet if you need all of them."
    )
    return chosen


def _letter(index: int) -> str:
    """Spreadsheet column name, so the note points at something the user sees."""
    name = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name


def _workbook_rows(path: Path, notes: list[str], wanted: str | None = None):
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        if wanted and wanted in workbook.sheetnames:
            # An explicit choice is never second-guessed, and never warned
            # about: the user has already been shown what else was in the file.
            sheet, ignored = workbook[wanted], []
        else:
            sheet, ignored = _pick_sheet(workbook)

        sample = []
        for index, row in enumerate(sheet.iter_rows(values_only=True)):
            if index >= MAX_SCORED_ROWS:
                break
            sample.append(row)
        block = _pick_block(sample, notes)

        if ignored:
            listed = ", ".join(f"'{name}'" for name in ignored[:8])
            more = f" and {len(ignored) - 8} more" if len(ignored) > 8 else ""
            notes.append(
                f"Read the sheet '{sheet.title}'. This workbook has "
                f"{len(ignored) + 1} sheets and the rest were not read: {listed}{more}. "
                "If that is the wrong one, split the workbook and upload the sheet you want."
            )
        if block is None:
            yield from sheet.iter_rows(values_only=True)
        else:
            lo, hi = block
            for row in sheet.iter_rows(values_only=True):
                yield row[lo:hi]
    finally:
        workbook.close()


# The encodings a CSV is allowed to arrive in, in the order they are tried.
# This list has to stay the same as the one in `safety._inspect_text`, which is
# what decides whether the file is accepted at all: safety deliberately admits
# Windows-1252 because firms export it constantly, so a reader that only
# understands UTF-8 rejects -- with a 500 -- precisely the files safety was
# written to let through. `utf-8-sig` first, so a BOM is consumed rather than
# becoming part of the first heading.
TEXT_ENCODINGS = ("utf-8-sig", "cp1252")


def _decode(path: Path) -> str:
    """Read a CSV as text, whichever of the accepted encodings it is in.

    Decoded whole rather than streamed on purpose. Streaming means committing
    to an encoding before the bytes that disprove it have been read, and a
    decode failure a thousand rows in has already yielded those thousand rows
    -- retrying in another encoding would emit them a second time. Uploads are
    size-capped well below memory, so reading once is the honest trade.
    """
    raw = path.read_bytes()
    for encoding in TEXT_ENCODINGS:
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue

    # Unreachable for anything that came through `accept`, which rejects this
    # first. Still stated, because this function is also reachable from a path
    # that was staged earlier, and a bare UnicodeDecodeError here surfaces as
    # "something went wrong at our end" rather than as a fact about the file.
    raise UnsupportedDocument(
        path.name, "the file is not readable as text in any expected encoding"
    )


def _csv_rows(path: Path):
    yield from csv.reader(io.StringIO(_decode(path), newline=""))
