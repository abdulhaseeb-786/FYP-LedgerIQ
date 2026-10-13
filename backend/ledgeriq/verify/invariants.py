"""The symbolic half of the engine.

Everything the vision model produces is reduced to a flat bag of *cells*, and
every accounting law is expressed as one linear equation over those cells. That
uniformity is what lets a single solver localise an error regardless of whether
it originated in a trial balance, a note schedule or a bank statement.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from decimal import Decimal

from ..ledger import SourceRef, TrialBalance
from ..money import PARITY_TOLERANCE, ZERO, quantise


class Severity(enum.StrEnum):
    BLOCKING = "blocking"  # statements cannot be issued while violated
    WARNING = "warning"


@dataclass(slots=True)
class Cell:
    """One extracted figure, addressable by a stable key.

    ``confidence`` comes from the OCR backend and becomes the repair cost: the
    solver prefers to blame characters the model was already unsure about.
    """

    key: str
    value: Decimal
    label: str = ""
    source: SourceRef | None = None
    locked: bool = False  # cross-checked or hand-confirmed; never a repair target
    confidence: float = 1.0


@dataclass(slots=True)
class Invariant:
    """``sum(coefficient * cell) == constant``.

    Written this way rather than as arbitrary Python predicates so the same
    objects feed both the checker and the MILP repair model.
    """

    name: str
    terms: dict[str, Decimal]
    constant: Decimal = ZERO
    severity: Severity = Severity.BLOCKING
    explain: str = ""
    tolerance: Decimal = PARITY_TOLERANCE

    def residual(self, cells: dict[str, Cell]) -> Decimal:
        acc = ZERO
        for key, coefficient in self.terms.items():
            cell = cells.get(key)
            if cell is None:
                raise KeyError(f"invariant {self.name!r} references unknown cell {key!r}")
            acc += coefficient * cell.value
        return quantise(acc - self.constant)

    def holds(self, cells: dict[str, Cell]) -> bool:
        return abs(self.residual(cells)) <= self.tolerance


@dataclass(slots=True)
class Violation:
    invariant: Invariant
    residual: Decimal

    @property
    def name(self) -> str:
        return self.invariant.name

    @property
    def severity(self) -> Severity:
        return self.invariant.severity

    def __str__(self) -> str:
        return f"{self.invariant.name}: out by {self.residual}"


@dataclass(slots=True)
class InvariantSet:
    cells: dict[str, Cell] = field(default_factory=dict)
    invariants: list[Invariant] = field(default_factory=list)

    def add_cell(self, cell: Cell) -> Cell:
        if cell.key in self.cells:
            raise ValueError(f"duplicate cell key {cell.key!r}")
        self.cells[cell.key] = cell
        return cell

    def add(self, invariant: Invariant) -> Invariant:
        self.invariants.append(invariant)
        return invariant

    def check(self) -> list[Violation]:
        return check(self.cells, self.invariants)

    @property
    def is_clean(self) -> bool:
        return not any(v.severity is Severity.BLOCKING for v in self.check())


def check(cells: dict[str, Cell], invariants: list[Invariant]) -> list[Violation]:
    out = []
    for inv in invariants:
        residual = inv.residual(cells)
        if abs(residual) > inv.tolerance:
            out.append(Violation(inv, residual))
    return out


# --- Builders for the invariants the accounting standards actually require ----


def cell_key(index: int, prefix: str = "tb") -> str:
    """Cells are addressed by row position, not by account code.

    Account codes are not unique in practice. A sub-ledger export repeats a
    control account on every branch, and a hand-maintained chart contains
    genuine duplicates. Keying on the code turned that into a hard failure with
    a message about cells that meant nothing to the user; a row position is
    unique by construction and is what the reviewer is looking at anyway.
    """
    return f"{prefix}:#{index}"


def from_trial_balance(tb: TrialBalance, prefix: str = "tb") -> InvariantSet:
    """Cells + laws for a trial balance.

    Produces debit/credit parity plus one roll-up per parent account that has
    children. The accounting equation is deliberately not asserted here: before
    the profit and loss accounts are closed to equity it is algebraically the
    same statement as parity, so it belongs to the statement compiler.
    """
    model = InvariantSet()
    keys = {index: cell_key(index, prefix) for index in range(len(tb.lines))}

    for index, line in enumerate(tb.lines):
        model.add_cell(
            Cell(
                key=keys[index],
                value=line.balance,
                label=f"{line.account.code} {line.account.name}".strip(),
                source=line.source,
                confidence=line.account.confidence or 1.0,
            )
        )

    model.add(
        Invariant(
            name="debit_credit_parity",
            terms={
                keys[index]: Decimal(1)
                for index, line in enumerate(tb.lines)
                if not line.is_subtotal
            },
            explain="Sum of all trial balance movements must be nil.",
        )
    )

    positions: dict[str, list[int]] = {}
    for index, line in enumerate(tb.lines):
        positions.setdefault(line.account.code, []).append(index)

    for parent, children in _parent_groups(tb).items():
        # A duplicated parent code cannot be rolled up unambiguously, so it is
        # left alone rather than guessed at.
        parent_rows = positions.get(parent, [])
        if len(parent_rows) != 1:
            continue

        terms = {keys[parent_rows[0]]: Decimal(1)}
        for child in children:
            terms[keys[child]] = Decimal(-1)
        model.add(
            Invariant(
                name=f"rollup:{parent}",
                terms=terms,
                explain=(
                    f"{tb.lines[parent_rows[0]].account.name} must equal the sum "
                    "of its sub-accounts."
                ),
            )
        )

    return model


def _parent_groups(tb: TrialBalance) -> dict[str, list[int]]:
    """Parent code to the row positions of its children."""
    groups: dict[str, list[int]] = {}
    for index, line in enumerate(tb.lines):
        if line.account.parent_code:
            groups.setdefault(line.account.parent_code, []).append(index)
    return groups


def document_total(
    lines: dict[str, Decimal], printed_total_key: str, prefix: str
) -> Invariant:
    """Line items must reconcile to the total printed on the same document.

    This is the check that catches a dropped row on an invoice or challan --
    the model read both the parts and the whole, so they have to agree.
    """
    terms = {f"{prefix}:{k}": Decimal(1) for k in lines}
    terms[printed_total_key] = Decimal(-1)
    return Invariant(
        name=f"document_total:{printed_total_key}",
        terms=terms,
        explain="Extracted line items must sum to the total printed on the document.",
    )


def from_running_balance(
    entries: list[tuple[Decimal, Decimal, Decimal]],
    opening_balance: Decimal = ZERO,
    prefix: str = "khata",
) -> InvariantSet:
    """Build invariant set for single-entry Khata running balances.

    Verifies that for every entry row t:
        balance[t] == balance[t-1] + debit[t] - credit[t]
    which is the universal accounting invariant of single-entry bookkeeping
    and Pakistani Khata registers.
    """
    model = InvariantSet()
    op_key = f"{prefix}:balance:0"
    model.add_cell(Cell(key=op_key, value=opening_balance, label="Opening Balance", locked=True))

    for t, (dr, cr, bal) in enumerate(entries, start=1):
        dr_key = f"{prefix}:debit:{t}"
        cr_key = f"{prefix}:credit:{t}"
        bal_key = f"{prefix}:balance:{t}"
        prev_bal_key = f"{prefix}:balance:{t-1}"

        model.add_cell(Cell(key=dr_key, value=dr, label=f"Row {t} Debit"))
        model.add_cell(Cell(key=cr_key, value=cr, label=f"Row {t} Credit"))
        model.add_cell(Cell(key=bal_key, value=bal, label=f"Row {t} Running Balance"))

        model.add(
            Invariant(
                name=f"running_balance:row_{t}",
                terms={
                    bal_key: Decimal(1),
                    prev_bal_key: Decimal(-1),
                    dr_key: Decimal(-1),
                    cr_key: Decimal(1),
                },
                explain=f"Running balance at row {t} must reconcile with prior balance and net movement.",
            )
        )

    return model

