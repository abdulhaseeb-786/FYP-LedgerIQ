"""Turning a reconstructed table into a trial balance.

The column layout is not known in advance. Every firm exports a different one:
code / name / debit / credit, or name / balance, or code / name / opening /
movement / closing. Rather than ask the user to map columns by hand -- which is
the tedium the project exists to remove -- the roles are inferred from what the
columns actually contain, and the inference is reported so a reviewer can
correct it in one click if it is wrong.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from ..ledger import Account, TrialBalance, TrialBalanceLine
from ..money import ZERO, quantise, try_parse_amount
from .document import Document, Row, Table

# A column is numeric if this share of its populated cells parse as amounts.
NUMERIC_COLUMN_RATIO = 0.6

# Account codes are short and mostly digits: "1010", "ACC-102", "4.1.2".
_CODE = re.compile(r"^[A-Za-z]{0,4}[-\s]?[\d][\d\-./]{1,12}$")

# A plain decimal amount: "123456.00", "-98.5". Deliberately anchored and
# single-dotted so a hierarchical code like "4.1.2" is not mistaken for one.
_PLAIN_AMOUNT = re.compile(r"^-?\d+\.\d{1,2}$")

# Headings that settle the question outright, in either direction. Content
# heuristics only run when the heading says nothing.
_AMOUNT_HEADINGS = frozenset(
    {"debit", "credit", "dr", "cr", "amount", "balance", "value", "total", "opening", "closing"}
)
_CODE_HEADINGS = frozenset({"code", "account code", "gl code", "a/c", "ac", "account no"})

_SUBTOTAL_MARKERS = ("total", "sub-total", "sub total", "grand total", "carried", "c/f", "b/f")

DEBIT_WORDS = {"debit", "dr"}
CREDIT_WORDS = {"credit", "cr"}


@dataclass(slots=True)
class ColumnRoles:
    code: int | None = None
    name: int | None = None
    debit: int | None = None
    credit: int | None = None
    balance: int | None = None

    @property
    def is_usable(self) -> bool:
        has_amounts = self.balance is not None or (
            self.debit is not None and self.credit is not None
        )
        return self.name is not None and has_amounts

    def describe(self) -> str:
        parts = [
            f"{role}=col{index}"
            for role, index in (
                ("code", self.code),
                ("name", self.name),
                ("debit", self.debit),
                ("credit", self.credit),
                ("balance", self.balance),
            )
            if index is not None
        ]
        return ", ".join(parts)


@dataclass(slots=True)
class PrintedTotals:
    """The grand total the document prints for itself.

    Worth capturing separately rather than folding into the rows: it is an
    independent read of the same figures, and an independent read is exactly
    what turns a list of equally plausible suspects into one.
    """

    debit: Decimal | None = None
    credit: Decimal | None = None
    source: object | None = None

    @property
    def is_usable(self) -> bool:
        return self.debit is not None and self.credit is not None


@dataclass(slots=True)
class ExtractionResult:
    trial_balance: TrialBalance
    roles: ColumnRoles
    printed_totals: PrintedTotals | None = None
    skipped: list[str] = field(default_factory=list)
    pages: list[int] = field(default_factory=list)

    @property
    def row_count(self) -> int:
        return len(self.trial_balance)


def read_trial_balance(
    table: Table, document: Document, *, period_label: str = ""
) -> ExtractionResult:
    roles = infer_roles(table)
    result = ExtractionResult(
        trial_balance=TrialBalance(period_label=period_label or "Unlabelled period"),
        roles=roles,
        pages=list(table.pages),
    )
    if not roles.is_usable:
        result.skipped.append(f"could not identify the columns ({roles.describe() or 'none'})")
        return result

    for index, row in enumerate(table.rows):
        line = _row_to_line(row, roles, document, index)
        if line is None:
            if row.joined:
                result.skipped.append(f"page {row.page}: {row.joined[:80]}")
            continue
        result.trial_balance.lines.append(line)

    result.printed_totals = _printed_totals(table, roles, document)
    return result


def _printed_totals(table: Table, roles: ColumnRoles, document: Document) -> PrintedTotals | None:
    """Read the grand total row, where the document prints one."""
    if roles.debit is None or roles.credit is None:
        return None

    for row in reversed(table.rows):
        label = row.text(roles.name).strip().lower()
        if not label.startswith("total") and "grand total" not in label:
            continue
        debit_cell, credit_cell = row.cell(roles.debit), row.cell(roles.credit)
        if debit_cell is None or credit_cell is None:
            continue
        totals = PrintedTotals(
            debit=debit_cell.amount,
            credit=credit_cell.amount,
            source=document.reference(row.page, debit_cell.bbox),
        )
        return totals if totals.is_usable else None
    return None


def infer_roles(table: Table) -> ColumnRoles:
    """Work out what each column is, from headings first and content second."""
    roles = ColumnRoles()
    columns = range(table.column_count or _widest(table))

    # Account codes parse as numbers, so a column of them would otherwise be
    # claimed as an amount column and the codes lost. Codes are recognised
    # first and taken out of contention.
    code_like = [index for index in columns if _looks_like_codes(table, index)]
    numeric = [
        index
        for index in columns
        if index not in code_like and _is_numeric_column(table, index)
    ]
    textual = [index for index in columns if index not in numeric]

    headings = {
        index: heading.lower() for index, heading in enumerate(table.headings()) if heading
    }

    for index in numeric:
        words = set(headings.get(index, "").replace("/", " ").split())
        if words & DEBIT_WORDS:
            roles.debit = index
        elif words & CREDIT_WORDS:
            roles.credit = index

    unlabelled = [i for i in numeric if i not in (roles.debit, roles.credit)]
    if roles.debit is None and roles.credit is None and len(numeric) >= 2:
        # No usable headings. A trial balance's last two numeric columns are its
        # debit and credit; anything to their left is an opening balance or a
        # movement, which is not what is being read here.
        roles.debit, roles.credit = numeric[-2], numeric[-1]
    elif len(numeric) == 1:
        roles.balance = numeric[0]
    elif unlabelled and (roles.debit is None) != (roles.credit is None):
        # Exactly one side was labelled; the nearest unlabelled column is the other.
        known = roles.debit if roles.debit is not None else roles.credit
        partner = min(unlabelled, key=lambda i: abs(i - known))
        if roles.debit is None:
            roles.debit = partner
        else:
            roles.credit = partner

    describable = [i for i in textual if i not in code_like]
    if describable:
        # The description column is the one carrying the most text.
        roles.name = max(describable, key=lambda index: _text_volume(table, index))
        preceding = [i for i in code_like if i < roles.name]
        roles.code = preceding[-1] if preceding else (code_like[0] if code_like else None)

    return roles


def _widest(table: Table) -> int:
    return max((max((cell.column for cell in row), default=0) + 1 for row in table.rows), default=0)


def _is_numeric_column(table: Table, column: int) -> bool:
    populated = [row.text(column) for row in table.rows if row.text(column)]
    if not populated:
        return False
    parsed = sum(1 for text in populated if try_parse_amount(text) is not None)
    return parsed / len(populated) >= NUMERIC_COLUMN_RATIO


def _text_volume(table: Table, column: int) -> int:
    return sum(len(row.text(column)) for row in table.rows)


def _looks_like_codes(table: Table, column: int) -> bool:
    """A column of short identifiers rather than a column of money.

    The distinction is not "does it parse as a number" -- an account code
    always will, and that is exactly the trap. An export written without
    thousands separators produces amounts like ``123456.00``, which match every
    naive code pattern there is; treating those columns as codes leaves the
    trial balance with no amounts at all and no obvious reason why.

    So the heading decides where it can, and where it cannot the content is
    judged on the markers only money carries: a two-place decimal tail, a
    thousands separator, brackets, or a CR/DR suffix.
    """
    heading = ""
    if _has_heading(table, column):
        heading = " ".join(table.headings()[column].lower().split())
    if heading:
        if heading in _AMOUNT_HEADINGS or any(word in _AMOUNT_HEADINGS for word in heading.split()):
            return False
        if heading in _CODE_HEADINGS:
            return True

    populated = [row.text(column).strip() for row in table.rows if row.text(column).strip()]
    if len(populated) < 3:
        return False

    if any(ch in text for text in populated for ch in ",()"):
        return False
    if any(text.upper().rstrip(".").endswith(("CR", "DR")) for text in populated):
        return False
    # A fifth of the column reading as plain money is enough: a code column
    # does not contain amounts, but an amount column can contain round figures
    # written without a decimal.
    if sum(1 for text in populated if _PLAIN_AMOUNT.match(text)) / len(populated) > 0.2:
        return False

    matches = sum(1 for text in populated if _CODE.match(text))
    return matches / len(populated) >= 0.6


def _has_heading(table: Table, column: int) -> bool:
    headings = table.headings()
    return column < len(headings) and bool(headings[column].strip())


def _row_to_line(
    row: Row, roles: ColumnRoles, document: Document, index: int
) -> TrialBalanceLine | None:
    name = row.text(roles.name).strip()
    if not name:
        return None

    balance, cell = _row_balance(row, roles)
    if balance is None:
        return None

    code = row.text(roles.code).strip() if roles.code is not None else ""
    return TrialBalanceLine(
        account=Account(code=code or f"R{index + 1:04d}", name=name),
        balance=balance,
        source=document.reference(row.page, cell.bbox) if cell else None,
        is_subtotal=is_subtotal(name),
    )


def _row_balance(row: Row, roles: ColumnRoles) -> tuple[Decimal | None, object]:
    if roles.balance is not None:
        cell = row.cell(roles.balance)
        return (cell.amount if cell else None), cell

    debit_cell = row.cell(roles.debit) if roles.debit is not None else None
    credit_cell = row.cell(roles.credit) if roles.credit is not None else None
    debit = debit_cell.amount if debit_cell else None
    credit = credit_cell.amount if credit_cell else None
    if debit is None and credit is None:
        return None, None

    # Whichever side carries the figure is the one to anchor the source
    # reference on, so a re-scan crops the number rather than an empty column.
    anchor = debit_cell if debit else credit_cell
    return quantise((debit or ZERO) - (credit or ZERO)), anchor


def is_subtotal(name: str) -> bool:
    lowered = name.lower()
    return any(marker in lowered for marker in _SUBTOTAL_MARKERS)
