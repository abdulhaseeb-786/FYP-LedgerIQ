"""The standard year-end adjustments.

Each rule knows how to compute itself and what it has to run after. Adding a
new adjustment means adding a class here and nothing else -- the engine picks
up the dependency declaration and orders the run accordingly.

Account codes for adjustment-created accounts are prefixed ``AJE-`` so that a
reviewer can tell at a glance which balances came out of the client's ledger
and which this system posted.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from ..ledger import Side
from ..money import ZERO, quantise, total
from .engine import Draft, Posting, WorkingSet
from .schedules import (
    DEFAULT_AGEING,
    Accrual,
    AgeBand,
    DebtorBalance,
    FixedAsset,
    PrepaidContract,
    age_debtors,
    depreciate,
    provision_required,
)

DEPRECIATION_EXPENSE = ("AJE-DEP-EXP", "Depreciation for the year", "PL.ADMIN")
ACCUMULATED_DEPRECIATION = ("AJE-ACC-DEP", "Accumulated depreciation", "BS.NCA.ACC_DEP")
PREPAYMENTS = ("AJE-PREPAID", "Prepayments", "BS.CA.ADVANCES")
ACCRUED_LIABILITIES = ("AJE-ACCRUED", "Accrued liabilities", "BS.CL.TRADE_PAYABLES")
DOUBTFUL_DEBT_EXPENSE = ("AJE-ECL-EXP", "Provision for doubtful debts", "PL.OTHER_EXPENSE")
DOUBTFUL_DEBT_PROVISION = ("AJE-ECL-PROV", "Provision for doubtful debts", "BS.CA.PROV_DOUBTFUL")
WPPF_EXPENSE = ("AJE-WPPF-EXP", "Workers' profit participation fund", "PL.OTHER_EXPENSE")
WPPF_PAYABLE = (
    "AJE-WPPF-PAY",
    "Workers' profit participation fund payable",
    "BS.CL.TRADE_PAYABLES",
)
TAX_EXPENSE = ("AJE-TAX-EXP", "Provision for taxation", "PL.TAXATION")
TAX_PAYABLE = ("AJE-TAX-PAY", "Provision for taxation", "BS.CL.TAX_PAYABLE")


def _pair(debit, credit, amount: Decimal) -> tuple[Posting, ...]:
    return (
        Posting(debit[0], debit[1], debit[2], Side.DEBIT, amount),
        Posting(credit[0], credit[1], credit[2], Side.CREDIT, amount),
    )


@dataclass(slots=True)
class DepreciationCharge:
    assets: list[FixedAsset]
    period_start: date
    period_end: date
    ref: str = "AJE-01"
    title: str = "Depreciation for the year"
    depends_on: tuple[str, ...] = ()

    def build(self, working: WorkingSet) -> Draft | None:
        schedule = depreciate(self.assets, self.period_start, self.period_end)
        if schedule.charge == 0:
            return None

        lines = [
            f"{row.asset.description}: {row.asset.rate}% "
            f"{row.asset.method.value.replace('_', ' ')} on {row.charge_base} "
            f"for {row.days_held} days = {row.charge}"
            for row in schedule.rows
            if row.charge
        ]
        return Draft(
            narration="Depreciation charged for the year",
            postings=_pair(DEPRECIATION_EXPENSE, ACCUMULATED_DEPRECIATION, schedule.charge),
            workings="\n".join(lines),
        )


@dataclass(slots=True)
class PrepaymentRelease:
    """Release the expired portion of prepayments to the profit and loss.

    Assumes the client has already capitalised the full payment in prepayments,
    which is the usual position on an unadjusted ledger.
    """

    contracts: list[PrepaidContract]
    period_start: date
    period_end: date
    ref: str = "AJE-02"
    title: str = "Prepayments released to expense"
    depends_on: tuple[str, ...] = ()

    def build(self, working: WorkingSet) -> Draft | None:
        released = [(c, c.released(self.period_start, self.period_end)) for c in self.contracts]
        released = [(c, amount) for c, amount in released if amount > 0]
        if not released:
            return None

        postings: list[Posting] = []
        # One debit per expense line so the charge lands in the right caption,
        # against a single credit to prepayments.
        by_line: dict[str, Decimal] = {}
        for contract, amount in released:
            by_line[contract.expense_line] = quantise(
                by_line.get(contract.expense_line, ZERO) + amount
            )
        for line_code, amount in sorted(by_line.items()):
            postings.append(
                Posting(
                    f"AJE-PPD-{line_code}",
                    "Prepayment released",
                    line_code,
                    Side.DEBIT,
                    amount,
                )
            )
        charge = total(by_line.values())
        postings.append(Posting(*PREPAYMENTS, Side.CREDIT, charge))

        workings = "\n".join(
            f"{c.description}: {c.amount} over {(c.covers_to - c.covers_from).days} days,"
            f" expired portion {amount}, unexpired {c.unexpired(self.period_end)}"
            for c, amount in released
        )
        return Draft(
            narration="Expired portion of prepayments charged to the period",
            postings=tuple(postings),
            workings=workings,
        )


@dataclass(slots=True)
class AccrualCharge:
    accruals: list[Accrual]
    ref: str = "AJE-03"
    title: str = "Expenses accrued at the reporting date"
    depends_on: tuple[str, ...] = ()

    def build(self, working: WorkingSet) -> Draft | None:
        live = [a for a in self.accruals if a.amount > 0]
        if not live:
            return None

        by_line: dict[str, Decimal] = {}
        for accrual in live:
            by_line[accrual.expense_line] = quantise(
                by_line.get(accrual.expense_line, ZERO) + accrual.amount
            )

        postings = [
            Posting(f"AJE-ACR-{line_code}", "Accrued expense", line_code, Side.DEBIT, amount)
            for line_code, amount in sorted(by_line.items())
        ]
        postings.append(Posting(*ACCRUED_LIABILITIES, Side.CREDIT, total(by_line.values())))

        return Draft(
            narration="Expenses incurred but not invoiced at the reporting date",
            postings=tuple(postings),
            workings="\n".join(f"{a.description}: {a.amount} ({a.basis})" for a in live),
        )


@dataclass(slots=True)
class DoubtfulDebtProvision:
    """Top the provision up to the level the ageing analysis requires.

    Posts the movement, not the closing balance -- a provision already carried
    in the ledger must not be charged to the profit and loss twice.
    """

    debtors: list[DebtorBalance]
    as_at: date
    bands: tuple[AgeBand, ...] = DEFAULT_AGEING
    ref: str = "AJE-04"
    title: str = "Provision for expected credit losses"
    depends_on: tuple[str, ...] = ()

    def build(self, working: WorkingSet) -> Draft | None:
        rows = age_debtors(self.debtors, self.as_at, self.bands)
        required = provision_required(rows)
        # Provision is a contra asset, so it is carried as a credit balance.
        carried = -working.line_total("BS.CA.PROV_DOUBTFUL")
        movement = quantise(required - carried)
        if movement == 0:
            return None

        debit, credit = DOUBTFUL_DEBT_EXPENSE, DOUBTFUL_DEBT_PROVISION
        if movement < 0:
            debit, credit = credit, debit

        workings = "\n".join(
            f"{row.band.label}: {row.gross} at {row.band.provision_rate}% = {row.provision}"
            for row in rows
            if row.gross
        )
        return Draft(
            narration=(
                "Provision for doubtful debts increased to the level indicated by the"
                " ageing analysis"
                if movement > 0
                else "Surplus provision for doubtful debts written back"
            ),
            postings=_pair(debit, credit, abs(movement)),
            workings=f"{workings}\nRequired {required}, carried {carried}, movement {movement}",
        )


@dataclass(slots=True)
class WorkersProfitParticipation:
    """Five percent of profit before tax, per the Companies Profits (Workers'
    Participation) Act 1968. Must run after every other charge, and before tax.
    """

    rate: Decimal = Decimal("5")
    ref: str = "AJE-05"
    title: str = "Workers' profit participation fund"
    depends_on: tuple[str, ...] = ("AJE-01", "AJE-02", "AJE-03", "AJE-04")

    def build(self, working: WorkingSet) -> Draft | None:
        profit = working.profit_before_tax
        if profit <= 0:
            return None

        # The charge is itself deductible in arriving at the base, so the
        # statutory computation is profit x rate / (100 + rate).
        charge = quantise(profit * self.rate / (Decimal(100) + self.rate))
        if charge == 0:
            return None

        return Draft(
            narration="Workers' profit participation fund charged for the year",
            postings=_pair(WPPF_EXPENSE, WPPF_PAYABLE, charge),
            workings=(
                f"Profit before WPPF and tax {profit}; "
                f"{self.rate}% of profit after the charge = {profit} x {self.rate}/"
                f"{Decimal(100) + self.rate} = {charge}"
            ),
        )


@dataclass(slots=True)
class TaxProvision:
    """Corporation tax on profit after the participation charge.

    ``minimum_tax_rate`` implements the turnover-based minimum under section 113
    of the Income Tax Ordinance: where the tax on profit falls below it, the
    minimum applies instead. Loss-making companies still pay it, which is the
    part hand-prepared accounts routinely miss.
    """

    rate: Decimal = Decimal("29")
    minimum_tax_rate: Decimal = Decimal("1.25")
    revenue_line: str = "PL.REVENUE"
    ref: str = "AJE-06"
    title: str = "Provision for taxation"
    depends_on: tuple[str, ...] = ("AJE-05",)

    def build(self, working: WorkingSet) -> Draft | None:
        profit = working.profit_before_tax
        turnover = -working.line_total(self.revenue_line)

        on_profit = quantise(max(profit, ZERO) * self.rate / Decimal(100))
        minimum = quantise(max(turnover, ZERO) * self.minimum_tax_rate / Decimal(100))
        charge = max(on_profit, minimum)
        if charge == 0:
            return None

        basis = "minimum tax on turnover" if minimum > on_profit else "tax on taxable profit"
        return Draft(
            narration=f"Provision for taxation for the year ({basis})",
            postings=_pair(TAX_EXPENSE, TAX_PAYABLE, charge),
            workings=(
                f"Profit before tax {profit} at {self.rate}% = {on_profit}\n"
                f"Turnover {turnover} at {self.minimum_tax_rate}% = {minimum}\n"
                f"Higher of the two charged: {charge}"
            ),
        )


@dataclass(slots=True)
class ManualAdjustment:
    """An entry the accountant enters by hand. Still goes through the DAG so it
    lands in the audit trail alongside everything else."""

    ref: str
    title: str
    narration: str
    postings: tuple[Posting, ...]
    workings: str = ""
    depends_on: tuple[str, ...] = field(default_factory=tuple)

    def build(self, working: WorkingSet) -> Draft | None:
        debits = total(p.amount for p in self.postings if p.side is Side.DEBIT)
        credits = total(p.amount for p in self.postings if p.side is Side.CREDIT)
        if debits != credits:
            raise ValueError(f"{self.ref}: manual entry is out by {debits - credits}")
        return Draft(narration=self.narration, postings=self.postings, workings=self.workings)
