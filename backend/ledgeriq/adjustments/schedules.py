"""Period-end schedules.

These compute the numbers; turning them into double entries is the job of
``adjustments.rules``. The split matters because the same depreciation schedule
is consumed twice -- once to post the charge for the year, and once by Module 3
to build the fixed asset note, which has to show cost, additions, disposals,
charge and written down value in the layout the Fifth Schedule prescribes.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from ..money import ZERO, money, quantise, total


class DepreciationMethod(enum.StrEnum):
    STRAIGHT_LINE = "straight_line"
    REDUCING_BALANCE = "reducing_balance"


@dataclass(frozen=True, slots=True)
class FixedAsset:
    """One line of the fixed asset register."""

    ref: str
    description: str
    category: str  # free text; groups the columns of the fixed asset note
    cost: Decimal
    acquired: date
    method: DepreciationMethod
    rate: Decimal  # annual percentage, e.g. Decimal("10") for 10%
    accumulated_depreciation: Decimal = ZERO
    residual_value: Decimal = ZERO
    disposed: date | None = None
    disposal_proceeds: Decimal = ZERO

    @property
    def written_down_value(self) -> Decimal:
        return quantise(self.cost - self.accumulated_depreciation)


@dataclass(frozen=True, slots=True)
class DepreciationRow:
    asset: FixedAsset
    # What the rate was actually applied to: cost less residual under straight
    # line, written down value under reducing balance. Printed in the working
    # paper, so it must be the real base and not the cost.
    charge_base: Decimal
    opening_cost: Decimal
    additions: Decimal
    disposals_cost: Decimal
    opening_depreciation: Decimal
    charge: Decimal
    disposals_depreciation: Decimal
    days_held: int

    @property
    def closing_cost(self) -> Decimal:
        return quantise(self.opening_cost + self.additions - self.disposals_cost)

    @property
    def closing_depreciation(self) -> Decimal:
        return quantise(
            self.opening_depreciation + self.charge - self.disposals_depreciation
        )

    @property
    def closing_wdv(self) -> Decimal:
        return quantise(self.closing_cost - self.closing_depreciation)


@dataclass(slots=True)
class DepreciationSchedule:
    period_start: date
    period_end: date
    rows: list[DepreciationRow] = field(default_factory=list)

    @property
    def charge(self) -> Decimal:
        return total(row.charge for row in self.rows)

    def by_category(self) -> dict[str, list[DepreciationRow]]:
        grouped: dict[str, list[DepreciationRow]] = {}
        for row in self.rows:
            grouped.setdefault(row.asset.category, []).append(row)
        return grouped


def depreciate(
    assets: list[FixedAsset], period_start: date, period_end: date
) -> DepreciationSchedule:
    """Charge for the period, pro-rated by days held.

    Pro-rating rather than charging a full year on additions is the treatment
    the Fifth Schedule expects and is also where hand-prepared schedules most
    often go wrong, so it is worth doing properly rather than approximating to
    whole months.
    """
    if period_end <= period_start:
        raise ValueError("period end must fall after period start")

    days_in_period = (period_end - period_start).days
    rows = []
    for asset in assets:
        held_from = max(asset.acquired, period_start)
        held_to = min(asset.disposed or period_end, period_end)
        days_held = max((held_to - held_from).days, 0)

        base = (
            asset.cost - asset.residual_value
            if asset.method is DepreciationMethod.STRAIGHT_LINE
            else asset.written_down_value
        )
        annual = base * asset.rate / Decimal(100)
        charge = quantise(annual * Decimal(days_held) / Decimal(days_in_period))

        # Never depreciate below residual value.
        headroom = asset.cost - asset.residual_value - asset.accumulated_depreciation
        charge = max(ZERO, min(charge, quantise(headroom)))

        acquired_in_period = asset.acquired >= period_start
        disposed_in_period = asset.disposed is not None and asset.disposed <= period_end

        rows.append(
            DepreciationRow(
                asset=asset,
                charge_base=quantise(base),
                opening_cost=ZERO if acquired_in_period else asset.cost,
                additions=asset.cost if acquired_in_period else ZERO,
                disposals_cost=asset.cost if disposed_in_period else ZERO,
                opening_depreciation=asset.accumulated_depreciation,
                charge=charge,
                disposals_depreciation=(
                    quantise(asset.accumulated_depreciation + charge)
                    if disposed_in_period
                    else ZERO
                ),
                days_held=days_held,
            )
        )
    return DepreciationSchedule(period_start, period_end, rows)


@dataclass(frozen=True, slots=True)
class PrepaidContract:
    """An amount paid up front that has to be released to expense over time."""

    ref: str
    description: str
    amount: Decimal
    covers_from: date
    covers_to: date
    expense_line: str  # taxonomy line code the release is charged to

    def released(self, period_start: date, period_end: date) -> Decimal:
        overlap_start = max(self.covers_from, period_start)
        overlap_end = min(self.covers_to, period_end)
        if overlap_end <= overlap_start:
            return ZERO
        span = (self.covers_to - self.covers_from).days
        if span <= 0:
            return quantise(self.amount)
        consumed = (overlap_end - overlap_start).days
        return quantise(self.amount * Decimal(consumed) / Decimal(span))

    def unexpired(self, as_at: date) -> Decimal:
        if as_at >= self.covers_to:
            return ZERO
        if as_at <= self.covers_from:
            return quantise(self.amount)
        span = (self.covers_to - self.covers_from).days
        remaining = (self.covers_to - as_at).days
        return quantise(self.amount * Decimal(remaining) / Decimal(span))


@dataclass(frozen=True, slots=True)
class Accrual:
    """An expense incurred but not yet invoiced at the reporting date."""

    ref: str
    description: str
    amount: Decimal
    expense_line: str
    basis: str = ""  # how the estimate was arrived at; printed in the working paper


@dataclass(frozen=True, slots=True)
class AgeBand:
    label: str
    upper_days: int | None  # None means "and older"
    provision_rate: Decimal  # percentage


# Rates a small audit practice would actually defend. Overridable per client;
# the numbers live here rather than in the engine so they can be argued about
# without touching code.
DEFAULT_AGEING = (
    AgeBand("Not yet due", 0, Decimal("0")),
    AgeBand("1 to 90 days", 90, Decimal("0")),
    AgeBand("91 to 180 days", 180, Decimal("25")),
    AgeBand("181 to 365 days", 365, Decimal("50")),
    AgeBand("Over one year", None, Decimal("100")),
)


@dataclass(frozen=True, slots=True)
class DebtorBalance:
    customer: str
    amount: Decimal
    due_date: date


@dataclass(slots=True)
class AgeingRow:
    band: AgeBand
    gross: Decimal
    provision: Decimal


def age_debtors(
    debtors: list[DebtorBalance], as_at: date, bands: tuple[AgeBand, ...] = DEFAULT_AGEING
) -> list[AgeingRow]:
    """Bucket receivables and compute the expected credit loss provision."""
    rows = [AgeingRow(band, ZERO, ZERO) for band in bands]
    for debtor in debtors:
        overdue = (as_at - debtor.due_date).days
        row = next(
            (r for r in rows if r.band.upper_days is not None and overdue <= r.band.upper_days),
            rows[-1],
        )
        row.gross = quantise(row.gross + debtor.amount)

    for row in rows:
        row.provision = quantise(row.gross * row.band.provision_rate / Decimal(100))
    return rows


def provision_required(rows: list[AgeingRow]) -> Decimal:
    return total(row.provision for row in rows)


def straight_line_rate(useful_life_years: int) -> Decimal:
    if useful_life_years <= 0:
        raise ValueError("useful life must be positive")
    return quantise(Decimal(100) / Decimal(useful_life_years), Decimal("0.0001"))


def as_money(value) -> Decimal:
    return money(value)
