"""Reconstructing tables from loose words, and stitching them across pages.

Commercial extractors are criticised in the literature for breaking a table
that continues over a page boundary into unrelated fragments. That criticism is
easy to make and slightly harder to fix, because "is this the same table?" has
no answer in the pixels of either page alone.

The test used here is geometric and structural rather than visual:

* the column separators found on the two pages line up within a tolerance
  proportional to the page width, and
* the continuation page either repeats the header verbatim or has no header at
  all -- a *different* header means a different table, however similar the
  columns look.

Getting this right is not cosmetic. A continued trial balance whose second page
is treated as its own table has its own, wrong, total, and the parity check
then fails against a figure nobody printed.
"""

from __future__ import annotations

import statistics
from decimal import Decimal

from ..money import try_parse_amount
from .document import BBox, Cell, Document, Page, Row, Table, Word

# Two words belong to the same row when their vertical centres are within this
# fraction of the median line height.
ROW_TOLERANCE = 0.6

# A vertical gutter has to be at least this wide, relative to the median word
# width, to count as a column separator rather than a wide space.
GUTTER_RATIO = 0.9

# How closely column separators on consecutive pages must agree, as a fraction
# of page width, for the tables to be treated as one.
COLUMN_ALIGNMENT_TOLERANCE = 0.02

# Words that appear in the header row of a financial export. Wide on purpose:
# this decides whether a row is a header at all, and a header mistaken for data
# corrupts the column mapping for the whole file. Two hits are required, so
# breadth costs little and a narrow list costs a rejected document.
HEADER_VOCABULARY = frozenset(
    {
        # Trial balances and ledgers
        "account", "code", "description", "particular", "head", "title", "name",
        "debit", "credit", "dr", "cr", "balance", "amount", "total", "opening",
        "closing", "adjustment", "note", "date", "reference", "ref", "narration",
        "quantity", "rate", "value", "current", "previous", "prior", "serial",
        "sr", "no", "gl", "journal", "entry", "voucher", "posted", "user",
        "detail", "remark", "type", "nature", "period", "id",
        # Bank statements and cash books
        "transaction", "txn", "deposit", "withdrawal", "payment", "receipt",
        "cheque", "chq", "instrument", "running", "in", "out",
        # Purchase and payment registers
        "supplier", "vendor", "payee", "party", "invoice", "bill", "gross",
        "net", "tax", "wht", "withheld", "ntn", "strn", "registration", "gst",
        "sales", "input", "output", "filer", "active", "atl", "company",
        "taxable", "section", "category",
        # Procurement documents
        "item", "product", "line", "qty", "uom", "unit", "measure", "price",
        "order", "delivery", "received",
    }
)


def extract(document: Document) -> list[Table]:
    """Reconstruct every table in the document, joining continuations."""
    tables: list[Table] = []
    for page in document:
        table = _page_table(page)
        if table is None:
            continue
        if tables and continues(tables[-1], table):
            _merge(tables[-1], table)
        else:
            tables.append(table)
    return tables


def _page_table(page: Page) -> Table | None:
    if not page.words:
        return None

    rows = _group_rows(page.words)
    if not rows:
        return None

    bounds = _column_bounds(page.words, page.width)
    built = [_build_row(words, bounds, page.number) for words in rows]

    header_index = _find_header(built)
    header = built.pop(header_index) if header_index is not None else None

    return Table(header=header, rows=built, column_bounds=bounds, pages=[page.number])


def _group_rows(words: list[Word]) -> list[list[Word]]:
    """Cluster words into lines by vertical position."""
    heights = [word.bottom - word.top for word in words if word.bottom > word.top]
    tolerance = (statistics.median(heights) if heights else 10.0) * ROW_TOLERANCE

    rows: list[list[Word]] = []
    for word in sorted(words, key=lambda w: (w.centre_y, w.x0)):
        if rows and abs(_centre(rows[-1]) - word.centre_y) <= tolerance:
            rows[-1].append(word)
        else:
            rows.append([word])
    return [sorted(row, key=lambda w: w.x0) for row in rows]


def _centre(row: list[Word]) -> float:
    return sum(word.centre_y for word in row) / len(row)


def _column_bounds(words: list[Word], page_width: float) -> list[float]:
    """Find the vertical gutters, using a coverage profile across the page.

    Every word paints its horizontal extent onto a one dimensional profile; the
    runs nobody painted are the gutters. This survives ragged columns far better
    than clustering on left edges, which breaks the moment one column is right
    aligned -- and in a trial balance the amount columns always are.
    """
    if not words:
        return [0.0, page_width]

    spans = sorted((word.x0, word.x1) for word in words)
    widths = [x1 - x0 for x0, x1 in spans if x1 > x0]
    minimum_gutter = (statistics.median(widths) if widths else 20.0) * GUTTER_RATIO

    gutters: list[tuple[float, float]] = []
    reach = spans[0][1]
    for x0, x1 in spans[1:]:
        if x0 - reach >= minimum_gutter:
            gutters.append((reach, x0))
        reach = max(reach, x1)

    bounds = [spans[0][0]]
    bounds.extend((left + right) / 2 for left, right in gutters)
    bounds.append(reach)
    return bounds


def _build_row(words: list[Word], bounds: list[float], page: int) -> Row:
    """Merge the words falling in each column band into one cell."""
    buckets: dict[int, list[Word]] = {}
    for word in words:
        buckets.setdefault(_column_of(word, bounds), []).append(word)

    cells = []
    for column, members in sorted(buckets.items()):
        members.sort(key=lambda w: w.x0)
        cells.append(
            Cell(
                text=" ".join(word.text for word in members),
                bbox=_union(member.bbox for member in members),
                # A cell is only as trustworthy as its least certain character.
                confidence=min(word.confidence for word in members),
                column=column,
            )
        )
    return Row(cells=cells, page=page, top=min(word.top for word in words))


def _column_of(word: Word, bounds: list[float]) -> int:
    centre = word.centre_x
    for index in range(len(bounds) - 1):
        if bounds[index] <= centre < bounds[index + 1]:
            return index
    return max(len(bounds) - 2, 0)


def _union(boxes) -> BBox:
    boxes = list(boxes)
    return (
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    )


def _find_header(rows: list[Row]) -> int | None:
    """The header is the first mostly-textual row that reads like column titles.

    Restricted to the top of the page: a "Total" row halfway down is textual
    too, and mistaking it for a header silently deletes a line.
    """
    for index, row in enumerate(rows[:5]):
        if row.numeric_columns:
            continue
        tokens = set()
        for token in row.joined.split():
            cleaned = token.strip(".:()#").lower()
            if not cleaned:
                continue
            tokens.add(cleaned)
            # Headers are written in the plural as often as the singular.
            if len(cleaned) > 3 and cleaned.endswith("s"):
                tokens.add(cleaned[:-1])
        if len(tokens & HEADER_VOCABULARY) >= 2:
            return index
    return None


def continues(previous: Table, candidate: Table) -> bool:
    """Is ``candidate`` the rest of ``previous``, carried onto the next page?"""
    if not previous.rows or not candidate.rows:
        return False
    if previous.column_count != candidate.column_count:
        return False

    span = max(previous.column_bounds[-1] - previous.column_bounds[0], 1.0)
    tolerance = span * COLUMN_ALIGNMENT_TOLERANCE
    aligned = all(
        abs(left - right) <= tolerance
        for left, right in zip(previous.column_bounds, candidate.column_bounds)
    )
    if not aligned:
        return False

    if candidate.header is None:
        return True
    # A repeated header continues the table; a different one starts a new one.
    return _normalise(candidate.headings()) == _normalise(previous.headings())


def _normalise(headings: list[str]) -> tuple[str, ...]:
    return tuple(" ".join(heading.lower().split()) for heading in headings)


def _merge(target: Table, addition: Table) -> None:
    target.rows.extend(addition.rows)
    target.pages.extend(addition.pages)


def carried_forward(table: Table, amount_column: int) -> Decimal | None:
    """The running total a continued page prints at its foot, where present.

    Ledgers carry a "balance carried forward" line onto the next page. It is an
    independent read of the same subtotal, so feeding it to the verifier is
    free extra evidence -- which is exactly what narrows the localiser from a
    list of suspects to one.
    """
    for row in reversed(table.rows):
        label = row.joined.lower()
        if "carried" in label or "c/f" in label or "b/f" in label:
            cell = row.cell(amount_column)
            if cell is not None:
                return try_parse_amount(cell.text)
    return None
