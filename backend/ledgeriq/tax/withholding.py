"""Module 5 -- withholding tax reconciliation.

Recomputes what should have been withheld on every vendor payment and compares
it to what actually was, then explains each difference.

The annual threshold is the part that cannot be done a row at a time and is
therefore the part hand-prepared schedules get wrong. Section 153 exempts a
payee until aggregate payments in the tax year exceed the threshold, and then
taxes the *whole* aggregate. So a vendor paid 30,000 three times is exempt on
the first two payments and liable on all 90,000 at the third -- which means the
correct deduction on the third payment is not 5% of 30,000. The payments are
therefore processed in date order, per payee, carrying a running total.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from ..money import ZERO, quantise, total
from .rates import RateNotFound, RateTable, load


class Finding(enum.StrEnum):
    CORRECT = "correct"
    UNDER_DEDUCTED = "under deducted"
    OVER_DEDUCTED = "over deducted"
    NOT_DEDUCTED = "not deducted"
    EXEMPT = "below the annual threshold"
    UNKNOWN_CATEGORY = "payment category not recognised"


@dataclass(frozen=True, slots=True)
class Payment:
    """One vendor payment as it appears in the purchase or payment register."""

    ref: str
    payee: str
    payee_ntn: str
    when: date
    gross_amount: Decimal
    category: str  # goods, services, services_reduced, contracts, rent, commission
    tax_deducted: Decimal = ZERO
    payee_is_company: bool = False
    payee_on_active_list: bool = True
    description: str = ""


@dataclass(slots=True)
class Assessment:
    payment: Payment
    finding: Finding
    applicable_rate: Decimal = ZERO
    section: str = ""
    required: Decimal = ZERO
    deducted: Decimal = ZERO
    cumulative_paid: Decimal = ZERO
    workings: str = ""

    @property
    def variance(self) -> Decimal:
        """Positive means the company under-deducted and carries the exposure."""
        return quantise(self.required - self.deducted)

    @property
    def is_exception(self) -> bool:
        return self.finding not in (Finding.CORRECT, Finding.EXEMPT)


@dataclass(slots=True)
class WithholdingReport:
    period_start: date
    period_end: date
    rate_version: str
    assessments: list[Assessment] = field(default_factory=list)

    @property
    def exceptions(self) -> list[Assessment]:
        return [a for a in self.assessments if a.is_exception]

    @property
    def under_deducted(self) -> Decimal:
        return total(a.variance for a in self.assessments if a.variance > 0)

    @property
    def over_deducted(self) -> Decimal:
        return total(-a.variance for a in self.assessments if a.variance < 0)

    @property
    def total_required(self) -> Decimal:
        return total(a.required for a in self.assessments)

    @property
    def total_deducted(self) -> Decimal:
        return total(a.deducted for a in self.assessments)

    @property
    def compliance_rate(self) -> float:
        if not self.assessments:
            return 1.0
        clean = sum(1 for a in self.assessments if not a.is_exception)
        return clean / len(self.assessments)

    def by_payee(self) -> dict[str, list[Assessment]]:
        grouped: dict[str, list[Assessment]] = {}
        for assessment in self.assessments:
            grouped.setdefault(assessment.payment.payee, []).append(assessment)
        return grouped


def review(
    payments: list[Payment],
    *,
    period_start: date,
    period_end: date,
    rates: RateTable | None = None,
    tolerance: Decimal = Decimal("1.00"),
) -> WithholdingReport:
    """Recompute withholding on every payment and report the differences."""
    rates = rates or load()
    report = WithholdingReport(
        period_start=period_start, period_end=period_end, rate_version=rates.version
    )

    # Thresholds are per payee per tax year, so payments have to be seen in
    # order within each payee rather than in register order.
    running: dict[tuple[str, str], Decimal] = {}
    for payment in sorted(payments, key=lambda p: (p.payee_ntn or p.payee, p.when, p.ref)):
        key = (payment.payee_ntn or payment.payee, payment.category)
        before = running.get(key, ZERO)
        after = quantise(before + payment.gross_amount)
        running[key] = after
        report.assessments.append(_assess(payment, rates, before, after, tolerance))

    report.assessments.sort(key=lambda a: (a.payment.when, a.payment.ref))
    return report


def _assess(
    payment: Payment,
    rates: RateTable,
    paid_before: Decimal,
    paid_after: Decimal,
    tolerance: Decimal,
) -> Assessment:
    try:
        rate = rates.withholding_for(payment.category, payment.when)
    except RateNotFound as exc:
        return Assessment(
            payment=payment,
            finding=Finding.UNKNOWN_CATEGORY,
            deducted=payment.tax_deducted,
            workings=str(exc),
        )

    percentage = rate.rate_for(
        is_company=payment.payee_is_company, on_active_list=payment.payee_on_active_list
    )
    assessment = Assessment(
        payment=payment,
        finding=Finding.CORRECT,
        applicable_rate=percentage,
        section=rate.section,
        deducted=payment.tax_deducted,
        cumulative_paid=paid_after,
    )

    if paid_after <= rate.annual_threshold:
        assessment.finding = Finding.EXEMPT
        assessment.workings = (
            f"Aggregate payments {paid_after} remain within the {rate.annual_threshold} "
            f"annual threshold for section {rate.section}"
        )
        return assessment

    # Once the threshold is crossed the whole aggregate becomes liable, so the
    # catch-up on the crossing payment covers everything paid so far.
    liable = payment.gross_amount
    caught_up = paid_before <= rate.annual_threshold and rate.annual_threshold > 0
    if caught_up:
        liable = paid_after

    assessment.required = quantise(liable * percentage / Decimal(100))
    listed = "" if payment.payee_on_active_list else "not "
    status = f"{listed}on the active taxpayer list"
    assessment.workings = (
        f"Section {rate.section} at {percentage}% "
        f"({'company' if payment.payee_is_company else 'other'}, "
        f"{status}) on {liable}"
        + (
            f", being the aggregate {paid_after} on which liability arises this payment"
            if caught_up
            else ""
        )
    )

    variance = assessment.variance
    if abs(variance) <= tolerance:
        assessment.finding = Finding.CORRECT
    elif payment.tax_deducted == 0:
        assessment.finding = Finding.NOT_DEDUCTED
    elif variance > 0:
        assessment.finding = Finding.UNDER_DEDUCTED
    else:
        assessment.finding = Finding.OVER_DEDUCTED

    return assessment
