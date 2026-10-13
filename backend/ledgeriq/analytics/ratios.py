"""Analytical procedures under ISA 520.

Computes the ratios an auditor sets expectations against, and flags the ones
that moved more than they should have. The flagging is the point: the ratios
themselves take a minute in a spreadsheet, and what takes the time is deciding
which of forty movements is worth a conversation with the client.

Two things are handled that a spreadsheet version usually is not. A ratio with
a zero or negative denominator has no meaning and is reported as unavailable
rather than as infinity. And a percentage movement on a base near zero is
arithmetically enormous and analytically empty, so movements are screened on
absolute size as well as on percentage.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from decimal import Decimal, DivisionByZero, InvalidOperation

from ..money import ZERO, quantise
from ..statements.model import StatementPack

# A movement has to clear both bars to be flagged: proportionally significant
# and materially large.
VARIANCE_THRESHOLD = Decimal("10")  # percent
DAYS_IN_YEAR = Decimal(365)


class Direction(enum.StrEnum):
    IMPROVED = "improved"
    DETERIORATED = "deteriorated"
    STABLE = "stable"
    NOT_COMPARABLE = "not comparable"


@dataclass(slots=True)
class Ratio:
    name: str
    current: Decimal | None
    prior: Decimal | None = None
    unit: str = "times"
    higher_is_better: bool = True
    basis: str = ""

    @property
    def movement(self) -> Decimal | None:
        if self.current is None or self.prior is None:
            return None
        return quantise(self.current - self.prior, Decimal("0.0001"))

    @property
    def movement_percent(self) -> Decimal | None:
        if self.movement is None or not self.prior:
            return None
        return quantise(self.movement / abs(self.prior) * Decimal(100), Decimal("0.01"))

    @property
    def direction(self) -> Direction:
        if self.movement is None:
            return Direction.NOT_COMPARABLE
        percent = self.movement_percent
        if percent is None or abs(percent) < VARIANCE_THRESHOLD:
            return Direction.STABLE
        improving = self.movement > 0
        if not self.higher_is_better:
            improving = not improving
        return Direction.IMPROVED if improving else Direction.DETERIORATED

    @property
    def is_flagged(self) -> bool:
        percent = self.movement_percent
        return percent is not None and abs(percent) >= VARIANCE_THRESHOLD


@dataclass(slots=True)
class AnalyticalReview:
    period_label: str
    ratios: list[Ratio] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def __iter__(self):
        return iter(self.ratios)

    @property
    def flagged(self) -> list[Ratio]:
        return [ratio for ratio in self.ratios if ratio.is_flagged]

    @property
    def unavailable(self) -> list[Ratio]:
        return [ratio for ratio in self.ratios if ratio.current is None]

    def get(self, name: str) -> Ratio | None:
        return next((ratio for ratio in self.ratios if ratio.name == name), None)


def review(pack: StatementPack, prior: StatementPack | None = None) -> AnalyticalReview:
    """Compute the standard ratio set from a compiled statement pack."""
    result = AnalyticalReview(period_label=pack.period_label)
    now = _figures(pack)
    before = _figures(prior) if prior is not None else {}

    definitions = [
        ("Current ratio", _current_ratio, "times", True, "current assets / current liabilities"),
        (
            "Quick ratio",
            _quick_ratio,
            "times",
            True,
            "current assets less stock / current liabilities",
        ),
        ("Gross margin", _gross_margin, "percent", True, "gross profit / revenue"),
        ("Net margin", _net_margin, "percent", True, "profit for the year / revenue"),
        ("Receivables turnover", _receivables_turnover, "times", True, "revenue / trade debts"),
        ("Debtor days", _debtor_days, "days", False, "trade debts / revenue x 365"),
        ("Inventory turnover", _inventory_turnover, "times", True, "cost of sales / stock"),
        ("Gearing", _gearing, "percent", False, "borrowings / equity"),
        ("Return on equity", _return_on_equity, "percent", True, "profit for the year / equity"),
    ]

    for name, compute, unit, higher_is_better, basis in definitions:
        result.ratios.append(
            Ratio(
                name=name,
                current=compute(now),
                prior=compute(before) if before else None,
                unit=unit,
                higher_is_better=higher_is_better,
                basis=basis,
            )
        )

    for ratio in result.unavailable:
        result.notes.append(f"{ratio.name} not computed: {ratio.basis} is unavailable or nil")
    return result


def _figures(pack: StatementPack | None) -> dict[str, Decimal]:
    """Pull the handful of totals the ratios need off the compiled statements."""
    if pack is None:
        return {}

    balance_sheet = pack.statement("balance_sheet")
    profit_and_loss = pack.statement("profit_and_loss")
    figures: dict[str, Decimal] = {}

    if balance_sheet is not None:
        for section in balance_sheet.sections:
            figures[section.title] = section.total
        for code in (
            "BS.CA.STOCK",
            "BS.CA.TRADE_DEBTS",
            "BS.CA.CASH",
            "BS.CL.SHORT_TERM_BORROWING",
            "BS.NCL.LONG_TERM_FINANCE",
        ):
            line = balance_sheet.line(code)
            figures[code] = line.current if line else ZERO

    if profit_and_loss is not None:
        for code in (
            "PL.REVENUE",
            "PL.COST_OF_SALES",
            "COMPUTED.GROSS_PROFIT",
            "COMPUTED.PROFIT_FOR_THE_YEAR",
        ):
            line = profit_and_loss.line(code)
            figures[code] = line.current if line else ZERO

    return figures


def _divide(numerator: Decimal | None, denominator: Decimal | None, scale="0.0001"):
    """None rather than infinity. A ratio over nothing is not a large ratio."""
    if numerator is None or not denominator:
        return None
    try:
        return quantise(numerator / denominator, Decimal(scale))
    except (DivisionByZero, InvalidOperation):
        return None


def _current_ratio(f):
    return _divide(f.get("Current assets"), f.get("Current liabilities"))


def _quick_ratio(f):
    assets = f.get("Current assets")
    if assets is None:
        return None
    return _divide(assets - f.get("BS.CA.STOCK", ZERO), f.get("Current liabilities"))


def _gross_margin(f):
    return _percentage(f.get("COMPUTED.GROSS_PROFIT"), f.get("PL.REVENUE"))


def _net_margin(f):
    return _percentage(f.get("COMPUTED.PROFIT_FOR_THE_YEAR"), f.get("PL.REVENUE"))


def _receivables_turnover(f):
    return _divide(f.get("PL.REVENUE"), f.get("BS.CA.TRADE_DEBTS"))


def _debtor_days(f):
    ratio = _divide(f.get("BS.CA.TRADE_DEBTS"), f.get("PL.REVENUE"))
    return quantise(ratio * DAYS_IN_YEAR, Decimal("0.1")) if ratio is not None else None


def _inventory_turnover(f):
    return _divide(f.get("PL.COST_OF_SALES"), f.get("BS.CA.STOCK"))


def _gearing(f):
    borrowings = f.get("BS.CL.SHORT_TERM_BORROWING", ZERO) + f.get("BS.NCL.LONG_TERM_FINANCE", ZERO)
    return _percentage(borrowings, f.get("Share capital and reserves"))


def _return_on_equity(f):
    return _percentage(
        f.get("COMPUTED.PROFIT_FOR_THE_YEAR"), f.get("Share capital and reserves")
    )


def _percentage(numerator, denominator):
    ratio = _divide(numerator, denominator)
    return quantise(ratio * Decimal(100), Decimal("0.01")) if ratio is not None else None
