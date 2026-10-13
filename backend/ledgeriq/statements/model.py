"""Shapes for a compiled set of financial statements.

Deliberately dumb containers. All the judgement lives in the compiler; these
exist so the Excel exporter, the API layer and the UI grid all read the same
structure rather than each reinventing "what is a balance sheet".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from ..money import quantise, total


@dataclass(slots=True)
class StatementLine:
    line_code: str
    caption: str
    current: Decimal
    prior: Decimal | None = None
    note_number: int | None = None
    indent: int = 0
    # Subtotals and totals carry no line_code of their own and are computed,
    # never extracted. The exporter turns these into live formulas.
    computed_from: tuple[str, ...] = ()
    emphasis: str = ""  # "", "subtotal", "total"

    @property
    def is_computed(self) -> bool:
        return bool(self.computed_from)

    @property
    def movement(self) -> Decimal | None:
        if self.prior is None:
            return None
        return quantise(self.current - self.prior)


@dataclass(slots=True)
class Section:
    title: str
    lines: list[StatementLine] = field(default_factory=list)
    total_caption: str = ""

    @property
    def total(self) -> Decimal:
        return total(line.current for line in self.lines if not line.is_computed)

    @property
    def prior_total(self) -> Decimal | None:
        if any(line.prior is None for line in self.lines):
            return None
        return total(line.prior for line in self.lines if not line.is_computed)


@dataclass(slots=True)
class Statement:
    key: str
    title: str
    subtitle: str = ""
    sections: list[Section] = field(default_factory=list)
    footer: list[StatementLine] = field(default_factory=list)

    def line(self, line_code: str) -> StatementLine | None:
        for section in self.sections:
            for line in section.lines:
                if line.line_code == line_code:
                    return line
        return next((line for line in self.footer if line.line_code == line_code), None)

    def all_lines(self):
        for section in self.sections:
            yield from section.lines
        yield from self.footer


@dataclass(slots=True)
class NoteColumn:
    heading: str
    values: list[Decimal] = field(default_factory=list)


@dataclass(slots=True)
class NoteRow:
    caption: str
    current: Decimal | None = None
    prior: Decimal | None = None
    indent: int = 0
    emphasis: str = ""


@dataclass(slots=True)
class Note:
    """One numbered explanatory note.

    ``rows`` covers the ordinary breakup case. ``matrix`` carries the
    multi-column disclosures -- the fixed asset schedule above all -- which the
    Fifth Schedule prescribes in a specific column layout.
    """

    number: int
    title: str
    line_codes: tuple[str, ...] = ()
    narrative: str = ""
    rows: list[NoteRow] = field(default_factory=list)
    matrix_headings: tuple[str, ...] = ()
    matrix: list[tuple] = field(default_factory=list)
    # What the note claims the face of the statement should show. Set
    # explicitly by matrix notes, where the figure is a column total rather
    # than the sum of the rows.
    disclosed_total: Decimal | None = None

    @property
    def total(self) -> Decimal:
        if self.disclosed_total is not None:
            return self.disclosed_total
        # The closing row of a breakup note is itself the total; counting it
        # again would double every note.
        return total(
            row.current
            for row in self.rows
            if row.current is not None and row.emphasis != "total"
        )

    @property
    def is_matrix(self) -> bool:
        return bool(self.matrix_headings)


@dataclass(slots=True)
class StatementPack:
    entity_name: str
    period_label: str
    standard: str
    currency: str = "PKR"
    statements: list[Statement] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)
    exceptions: list[str] = field(default_factory=list)

    def statement(self, key: str) -> Statement | None:
        return next((s for s in self.statements if s.key == key), None)

    def note(self, number: int) -> Note | None:
        return next((n for n in self.notes if n.number == number), None)

    def note_for(self, line_code: str) -> Note | None:
        return next((n for n in self.notes if line_code in n.line_codes), None)

    @property
    def is_issuable(self) -> bool:
        """Statements do not go out of the door with unresolved exceptions."""
        return not self.exceptions
