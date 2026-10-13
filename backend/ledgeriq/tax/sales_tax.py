"""Module 5, second half -- sales tax input validation.

Checks the input tax claimed on the purchase register against what the invoices
actually support, and applies the two restrictions that catch people out: input
tax on exempt supplies is not claimable at all, and total input tax is capped at
a percentage of output tax with the excess carried forward rather than refunded.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from ..money import ZERO, quantise, total
from .rates import RateNotFound, RateTable, load


class InputFinding(enum.StrEnum):
    ALLOWED = "allowed"
    RATE_MISMATCH = "input tax does not agree with the applicable rate"
    NOT_CLAIMABLE = "input tax on an exempt supply is not claimable"
    UNREGISTERED_SUPPLIER = "supplier is not registered for sales tax"
    NO_INVOICE = "no tax invoice held"
    UNKNOWN_RATE = "supply category not recognised"


@dataclass(frozen=True, slots=True)
class PurchaseLine:
    ref: str
    supplier: str
    supplier_strn: str
    when: date
    taxable_value: Decimal
    input_tax_claimed: Decimal
    rate_code: str = "standard"
    has_tax_invoice: bool = True
    description: str = ""

    @property
    def supplier_is_registered(self) -> bool:
        return bool(self.supplier_strn.strip())


@dataclass(slots=True)
class InputAssessment:
    line: PurchaseLine
    finding: InputFinding
    applicable_rate: Decimal = ZERO
    allowable: Decimal = ZERO
    claimed: Decimal = ZERO
    workings: str = ""

    @property
    def variance(self) -> Decimal:
        """Positive means more was claimed than the invoice supports."""
        return quantise(self.claimed - self.allowable)

    @property
    def is_exception(self) -> bool:
        return self.finding is not InputFinding.ALLOWED


@dataclass(slots=True)
class SalesTaxReturn:
    """Annex-C shaped summary: what goes on the return and why."""

    period: str
    output_tax: Decimal
    rate_version: str
    assessments: list[InputAssessment] = field(default_factory=list)
    input_tax_limit: Decimal = Decimal("100")

    @property
    def exceptions(self) -> list[InputAssessment]:
        return [a for a in self.assessments if a.is_exception]

    @property
    def claimed_input_tax(self) -> Decimal:
        return total(a.claimed for a in self.assessments)

    @property
    def allowable_input_tax(self) -> Decimal:
        return total(a.allowable for a in self.assessments)

    @property
    def cap(self) -> Decimal:
        return quantise(self.output_tax * self.input_tax_limit / Decimal(100))

    @property
    def admissible_input_tax(self) -> Decimal:
        """Allowable input tax, restricted to the statutory percentage of output."""
        return min(self.allowable_input_tax, self.cap)

    @property
    def carried_forward(self) -> Decimal:
        return quantise(self.allowable_input_tax - self.admissible_input_tax)

    @property
    def net_payable(self) -> Decimal:
        return quantise(self.output_tax - self.admissible_input_tax)

    @property
    def over_claimed(self) -> Decimal:
        return quantise(max(self.claimed_input_tax - self.allowable_input_tax, ZERO))


def review(
    purchases: list[PurchaseLine],
    *,
    period: str,
    output_tax: Decimal,
    rates: RateTable | None = None,
    tolerance: Decimal = Decimal("1.00"),
) -> SalesTaxReturn:
    rates = rates or load()
    result = SalesTaxReturn(
        period=period,
        output_tax=output_tax,
        rate_version=rates.version,
        input_tax_limit=rates.input_tax_limit,
    )
    result.assessments = [_assess(line, rates, tolerance) for line in purchases]
    return result


def _assess(line: PurchaseLine, rates: RateTable, tolerance: Decimal) -> InputAssessment:
    assessment = InputAssessment(
        line=line, finding=InputFinding.ALLOWED, claimed=line.input_tax_claimed
    )

    try:
        rate = rates.sales_tax_for(line.rate_code, line.when)
    except RateNotFound as exc:
        assessment.finding = InputFinding.UNKNOWN_RATE
        assessment.workings = str(exc)
        return assessment

    assessment.applicable_rate = rate.rate
    expected = quantise(line.taxable_value * rate.rate / Decimal(100))
    assessment.workings = f"{rate.description} at {rate.rate}% on {line.taxable_value} = {expected}"

    # Order matters: a claim can fail for more than one reason and the reviewer
    # needs the one that disallows it outright, not the arithmetic difference.
    if not rate.claimable:
        assessment.finding = InputFinding.NOT_CLAIMABLE
        assessment.allowable = ZERO
        return assessment
    if not line.has_tax_invoice:
        assessment.finding = InputFinding.NO_INVOICE
        assessment.allowable = ZERO
        return assessment
    if not line.supplier_is_registered:
        assessment.finding = InputFinding.UNREGISTERED_SUPPLIER
        assessment.allowable = ZERO
        return assessment

    assessment.allowable = expected
    if abs(assessment.variance) > tolerance:
        assessment.finding = InputFinding.RATE_MISMATCH
    return assessment
