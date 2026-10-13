"""Module 4 -- bank reconciliation.

Produces the statement an accountant actually files: the bridge from the
balance the bank says you have to the balance your cash book says you have,
with every difference classified and listed.

The matching side of it is hard for a specific reason. Bank narrations are
truncated and mechanical -- ``FT-IBFT-00291``, ``CHQ DEP 88123-PKR`` -- while
cash book narrations are written by a person -- ``Cheque received, Beta Mills``.
There is often no shared vocabulary at all. So description similarity is a
tie-breaker here, never the deciding factor: the amount has to agree, the date
has to fall inside the clearing window, and only then does the wording help
choose between two candidates that both fit.
"""

from __future__ import annotations

import enum
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from rapidfuzz import fuzz

from ..money import quantise, total
from .core import Entry, Matching, build_candidates, solve, within_days

# Cheques clear slowly. Five working days either side is the window a reviewer
# would accept without comment.
CLEARING_WINDOW_DAYS = 5

# Bank charges and mark-up are usually a few rupees out between the bank's
# calculation and the cash book accrual.
AMOUNT_TOLERANCE = Decimal("0.00")

WEIGHT_DATE = 0.25
WEIGHT_DESCRIPTION = 0.15
WEIGHT_REFERENCE = 0.20
WEIGHT_AMOUNT = 0.40

# Digit runs of four or more inside a narration are cheque or instrument
# numbers, and they are the single most reliable signal either side carries.
_INSTRUMENT = re.compile(r"\d{4,}")


class Category(enum.StrEnum):
    UNPRESENTED_CHEQUE = "unpresented cheque"
    UNCLEARED_DEPOSIT = "uncleared deposit"
    BANK_CHARGE = "direct bank deduction"
    DIRECT_CREDIT = "direct credit not in cash book"


@dataclass(slots=True)
class ReconcilingItem:
    entry: Entry
    category: Category

    @property
    def amount(self) -> Decimal:
        return self.entry.amount


@dataclass(slots=True)
class BankReconciliation:
    """A bank reconciliation statement, in the order it is presented."""

    as_at: date
    bank_balance: Decimal
    cash_book_balance: Decimal
    matching: Matching
    items: list[ReconcilingItem] = field(default_factory=list)

    def of(self, category: Category) -> list[ReconcilingItem]:
        return [item for item in self.items if item.category is category]

    @property
    def unpresented_cheques(self) -> Decimal:
        return total(item.amount for item in self.of(Category.UNPRESENTED_CHEQUE))

    @property
    def uncleared_deposits(self) -> Decimal:
        return total(item.amount for item in self.of(Category.UNCLEARED_DEPOSIT))

    @property
    def bank_only_movements(self) -> Decimal:
        """Charges and credits the bank has put through that the ledger has not."""
        return total(
            item.amount
            for item in self.items
            if item.category in (Category.BANK_CHARGE, Category.DIRECT_CREDIT)
        )

    @property
    def adjusted_cash_book_balance(self) -> Decimal:
        """The cash book once the entries it is missing are put through."""
        return quantise(self.cash_book_balance + self.bank_only_movements)

    @property
    def adjusted_bank_balance(self) -> Decimal:
        """The bank once the items still in transit are allowed for.

        Every amount already carries its own sign -- an unpresented cheque is
        a negative -- so these are added, not subtracted. Subtracting a figure
        that is already negative is the single most common arithmetic error in
        a hand-prepared reconciliation and it is worth not reproducing.
        """
        return quantise(
            self.bank_balance + self.uncleared_deposits + self.unpresented_cheques
        )

    @property
    def residual(self) -> Decimal:
        """Nil when the reconciliation is complete. Anything else is unexplained."""
        return quantise(self.adjusted_bank_balance - self.adjusted_cash_book_balance)

    @property
    def is_reconciled(self) -> bool:
        return self.residual == 0

    @property
    def match_rate(self) -> float:
        matched = len(self.matching.matched_left)
        attempted = matched + len(self.matching.unmatched_left)
        return matched / attempted if attempted else 1.0


def reconcile(
    bank: list[Entry],
    cash_book: list[Entry],
    *,
    as_at: date,
    bank_balance: Decimal,
    cash_book_balance: Decimal,
    window_days: int = CLEARING_WINDOW_DAYS,
    tolerance: Decimal = AMOUNT_TOLERANCE,
) -> BankReconciliation:
    candidates = build_candidates(
        cash_book,
        bank,
        lambda ours, theirs: _score(ours, theirs, window_days, tolerance),
        threshold=0.55,
        amount_tolerance=tolerance,
        # _score refuses any pairing whose amounts differ or whose dates fall
        # outside the clearing window, so the engine is told both rather than
        # generating candidates it will certainly reject.
        amounts_must_agree=True,
        group_window_days=window_days,
    )
    matching = solve(cash_book, bank, candidates)

    reconciliation = BankReconciliation(
        as_at=as_at,
        bank_balance=bank_balance,
        cash_book_balance=cash_book_balance,
        matching=matching,
    )
    reconciliation.items = _classify(matching)
    return reconciliation


def _score(ours: list[Entry], theirs: list[Entry], window: int, tolerance: Decimal):
    """Amount first, then date, then wording. Returns None if not worth solving."""
    if abs(total(e.amount for e in ours) - total(e.amount for e in theirs)) > tolerance:
        return None

    pairs = [(one, other) for one in ours for other in theirs]
    if not all(within_days(one, other, window) for one, other in pairs):
        return None

    grouped = len(ours) + len(theirs) > 2
    reasons = [
        f"{max(len(ours), len(theirs))} items sum to the amount" if grouped else "amount agrees"
    ]
    score = WEIGHT_AMOUNT

    gaps = [
        abs((one.when - other.when).days) for one, other in pairs if one.when and other.when
    ]
    if gaps:
        score += WEIGHT_DATE * max(1 - (max(gaps) / window if window else 0), 0.0)
        reasons.append("same date" if max(gaps) == 0 else f"{max(gaps)} day(s) apart")
    else:
        score += WEIGHT_DATE * 0.5

    instrument = _shared_instrument(pairs)
    if instrument:
        score += WEIGHT_REFERENCE
        reasons.append(f"instrument {instrument} appears on both sides")

    similarity = max(
        fuzz.token_set_ratio(one.description.lower(), other.description.lower()) / 100
        for one, other in pairs
    )
    score += WEIGHT_DESCRIPTION * similarity
    if similarity > 0.6:
        reasons.append("narrations agree")

    return score, reasons


def _shared_instrument(pairs) -> str | None:
    """A cheque number quoted on both sides settles the match on its own."""
    for one, other in pairs:
        ours = set(_INSTRUMENT.findall(f"{one.ref} {one.description}"))
        theirs = set(_INSTRUMENT.findall(f"{other.ref} {other.description}"))
        shared = ours & theirs
        if shared:
            return sorted(shared)[0]
    return None


def _classify(matching: Matching) -> list[ReconcilingItem]:
    """Sort what did not match into the four categories the statement needs.

    The rule is direction plus which side the item is stranded on. A payment in
    the cash book that the bank has not seen is a cheque that has not been
    presented; a receipt the bank has not seen is a deposit still clearing.
    """
    items = []
    for entry in matching.unmatched_left:  # in the cash book, not on the statement
        category = (
            Category.UNPRESENTED_CHEQUE if entry.amount < 0 else Category.UNCLEARED_DEPOSIT
        )
        items.append(ReconcilingItem(entry, category))

    for entry in matching.unmatched_right:  # on the statement, not in the cash book
        category = Category.BANK_CHARGE if entry.amount < 0 else Category.DIRECT_CREDIT
        items.append(ReconcilingItem(entry, category))

    return items


def to_entries(rows, *, prefix: str = "") -> list[Entry]:
    """Convenience for turning parsed statement rows into entries."""
    return [
        Entry(
            ref=f"{prefix}{row['ref']}",
            amount=row["amount"],
            when=row.get("date"),
            description=row.get("description", ""),
        )
        for row in rows
    ]
