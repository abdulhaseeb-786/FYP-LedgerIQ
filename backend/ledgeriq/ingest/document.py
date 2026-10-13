"""What a page looks like once something has read it.

Every ingestion backend -- digital PDF, spreadsheet, quantised vision model --
produces the same structure, so the table reconstruction and the symbolic
verification downstream do not care which one ran. That indirection is what
lets the pipeline fall back from a model to a text layer, or run at all on a
machine with no GPU.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from ..ledger import SourceRef
from ..money import try_parse_amount

BBox = tuple[float, float, float, float]  # x0, top, x1, bottom, in page points


@dataclass(frozen=True, slots=True)
class Word:
    text: str
    bbox: BBox
    confidence: float = 1.0

    @property
    def x0(self) -> float:
        return self.bbox[0]

    @property
    def x1(self) -> float:
        return self.bbox[2]

    @property
    def top(self) -> float:
        return self.bbox[1]

    @property
    def bottom(self) -> float:
        return self.bbox[3]

    @property
    def centre_x(self) -> float:
        return (self.bbox[0] + self.bbox[2]) / 2

    @property
    def centre_y(self) -> float:
        return (self.bbox[1] + self.bbox[3]) / 2


@dataclass(slots=True)
class Cell:
    """One extracted table cell, with the pixels it came from.

    ``bbox`` is what the re-scan loop crops when the symbolic checker blames
    this figure, so it has to survive all the way through table assembly.
    """

    text: str
    bbox: BBox
    confidence: float = 1.0
    column: int = 0

    @property
    def amount(self) -> Decimal | None:
        return try_parse_amount(self.text)

    @property
    def is_numeric(self) -> bool:
        return self.amount is not None and any(ch.isdigit() for ch in self.text)


@dataclass(slots=True)
class Row:
    cells: list[Cell] = field(default_factory=list)
    page: int = 1
    top: float = 0.0

    def __iter__(self):
        return iter(self.cells)

    def __len__(self) -> int:
        return len(self.cells)

    def cell(self, column: int) -> Cell | None:
        return next((c for c in self.cells if c.column == column), None)

    def text(self, column: int) -> str:
        cell = self.cell(column)
        return cell.text if cell else ""

    @property
    def joined(self) -> str:
        return " ".join(cell.text for cell in self.cells if cell.text).strip()

    @property
    def numeric_columns(self) -> set[int]:
        return {cell.column for cell in self.cells if cell.is_numeric}


@dataclass(slots=True)
class Table:
    """A reconstructed table, possibly spanning several pages."""

    header: Row | None = None
    rows: list[Row] = field(default_factory=list)
    column_bounds: list[float] = field(default_factory=list)
    pages: list[int] = field(default_factory=list)

    def __iter__(self):
        return iter(self.rows)

    def __len__(self) -> int:
        return len(self.rows)

    @property
    def column_count(self) -> int:
        return max((len(self.column_bounds) - 1, 0))

    @property
    def spans_pages(self) -> bool:
        return len(self.pages) > 1

    def headings(self) -> list[str]:
        if self.header is None:
            return []
        return [self.header.text(i) for i in range(self.column_count)]


@dataclass(slots=True)
class Page:
    number: int
    width: float
    height: float
    words: list[Word] = field(default_factory=list)
    # Set when the page came out of a model rather than a text layer; drives
    # whether the pipeline bothers offering a re-scan.
    rasterised: bool = False

    @property
    def mean_confidence(self) -> float:
        if not self.words:
            return 0.0
        return sum(word.confidence for word in self.words) / len(self.words)


@dataclass(slots=True)
class Document:
    document_id: str
    source_path: str
    backend: str
    pages: list[Page] = field(default_factory=list)
    # What the reader decided on the user's behalf. A workbook with nine sheets
    # gives up eight of them and the reader has to say which and why, because
    # the alternative -- compiling statements from whichever tab was open when
    # somebody last saved -- is a wrong answer delivered silently.
    notes: list[str] = field(default_factory=list)

    def __iter__(self):
        return iter(self.pages)

    def __len__(self) -> int:
        return len(self.pages)

    def reference(self, page: int, bbox: BBox) -> SourceRef:
        return SourceRef(document_id=self.document_id, page=page, bbox=bbox)
