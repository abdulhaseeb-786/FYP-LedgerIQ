"""Core accounting types shared by every module.

A trial balance is held as signed balances internally (debit positive, credit
negative) because that makes every roll-up a plain sum. The debit/credit column
split is only reintroduced when something is printed.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field, replace
from decimal import Decimal

from .money import ZERO, money, quantise, total


class Element(enum.StrEnum):
    """The five accounting elements. Fixes the natural side of a balance."""

    ASSET = "asset"
    LIABILITY = "liability"
    EQUITY = "equity"
    INCOME = "income"
    EXPENSE = "expense"

    @property
    def natural_side(self) -> Side:
        return _NATURAL_SIDE[self]

    @property
    def is_balance_sheet(self) -> bool:
        return self in (Element.ASSET, Element.LIABILITY, Element.EQUITY)


class Side(enum.StrEnum):
    DEBIT = "debit"
    CREDIT = "credit"

    @property
    def opposite(self) -> Side:
        return Side.CREDIT if self is Side.DEBIT else Side.DEBIT


_NATURAL_SIDE = {
    Element.ASSET: Side.DEBIT,
    Element.EXPENSE: Side.DEBIT,
    Element.LIABILITY: Side.CREDIT,
    Element.EQUITY: Side.CREDIT,
    Element.INCOME: Side.CREDIT,
}


@dataclass(frozen=True, slots=True)
class Account:
    """A single line of the client's own chart of accounts.

    ``element`` and ``line_code`` are empty until Module 1 has classified it.
    """

    code: str
    name: str
    element: Element | None = None
    line_code: str | None = None
    note_ref: str | None = None
    parent_code: str | None = None
    confidence: float = 0.0
    classified_by: str = ""

    @property
    def is_classified(self) -> bool:
        return self.element is not None and self.line_code is not None


@dataclass(slots=True)
class TrialBalanceLine:
    account: Account
    balance: Decimal  # signed: debit positive, credit negative
    source: SourceRef | None = None
    # Subtotal rows are printed on the source document but are not postable.
    # They are kept because they give the solver a second, independent read on
    # the same figures -- which is what makes roll-up errors localisable.
    is_subtotal: bool = False

    @property
    def debit(self) -> Decimal:
        return self.balance if self.balance > 0 else ZERO

    @property
    def credit(self) -> Decimal:
        return -self.balance if self.balance < 0 else ZERO

    @property
    def side(self) -> Side:
        return Side.DEBIT if self.balance >= 0 else Side.CREDIT


@dataclass(frozen=True, slots=True)
class SourceRef:
    """Where a figure came from on the page. Drives the re-scan crop."""

    document_id: str
    page: int
    bbox: tuple[float, float, float, float]  # x0, y0, x1, y1 in page points


@dataclass(slots=True)
class TrialBalance:
    period_label: str
    lines: list[TrialBalanceLine] = field(default_factory=list)
    currency: str = "PKR"

    def __iter__(self):
        return iter(self.lines)

    def __len__(self) -> int:
        return len(self.lines)

    def by_code(self, code: str) -> TrialBalanceLine | None:
        return next((ln for ln in self.lines if ln.account.code == code), None)

    @property
    def postable(self) -> list[TrialBalanceLine]:
        return [ln for ln in self.lines if not ln.is_subtotal]

    @property
    def total_debits(self) -> Decimal:
        return total(ln.debit for ln in self.postable)

    @property
    def total_credits(self) -> Decimal:
        return total(ln.credit for ln in self.postable)

    @property
    def parity_delta(self) -> Decimal:
        return quantise(self.total_debits - self.total_credits)

    def of_element(self, element: Element) -> list[TrialBalanceLine]:
        return [ln for ln in self.postable if ln.account.element is element]

    def unclassified(self) -> list[TrialBalanceLine]:
        return [ln for ln in self.postable if not ln.account.is_classified]

    def copy(self) -> TrialBalance:
        return TrialBalance(
            period_label=self.period_label,
            currency=self.currency,
            lines=[replace(ln) for ln in self.lines],
        )


@dataclass(frozen=True, slots=True)
class JournalLine:
    account_code: str
    side: Side
    amount: Decimal
    narration: str = ""

    @property
    def signed(self) -> Decimal:
        return self.amount if self.side is Side.DEBIT else -self.amount


@dataclass(frozen=True, slots=True)
class JournalEntry:
    """A balanced double entry. Refuses to exist if it does not balance."""

    ref: str
    date: str
    narration: str
    lines: tuple[JournalLine, ...]
    source_module: str = ""
    workings: str = ""

    def __post_init__(self) -> None:
        if len(self.lines) < 2:
            raise ValueError(f"{self.ref}: an entry needs at least two lines")
        drift = total(ln.signed for ln in self.lines)
        if drift != 0:
            raise ValueError(f"{self.ref}: entry is out by {drift}")

    @property
    def amount(self) -> Decimal:
        return total(ln.amount for ln in self.lines if ln.side is Side.DEBIT)

    def affects(self, account_code: str) -> bool:
        return any(ln.account_code == account_code for ln in self.lines)

    def movement_on(self, account_code: str) -> Decimal:
        return total(ln.signed for ln in self.lines if ln.account_code == account_code)


def entry(ref: str, date: str, narration: str, postings, **kwargs) -> JournalEntry:
    """Build an entry from ``(code, side, amount)`` triples."""
    lines = tuple(
        JournalLine(code, Side(side), money(amount)) for code, side, amount in postings
    )
    return JournalEntry(ref=ref, date=date, narration=narration, lines=lines, **kwargs)
