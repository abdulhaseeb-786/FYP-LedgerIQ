"""Bank reconciliation, three-way matching, tax review and journal testing.

Grouped together because they share a shape: upload one or more working files,
run a module, read a report. None of them writes to the ledger, so all four
remain available on a finalised engagement -- an auditor still has to be able
to run analytical procedures over a file that has been signed.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from pydantic import Field
from sqlalchemy.orm import Session

from ... import service, workflows
from ...datasets import SPECS, Kind
from ...db import User, get_session
from ...errors import LimitExceeded
from ...limits import LIMITS
from ..deps import current_user, for_engagement
from ..schemas import Model

router = APIRouter(prefix="/engagements/{engagement_id}", tags=["reconciliation and review"])

CHUNK = 1024 * 1024


# --- Wire shapes -------------------------------------------------------------


class DatasetOut(Model):
    kind: str
    title: str
    describes: str
    filename: str
    rows: int
    problems: list[str]
    mapping: str
    uploaded_at: str
    is_present: bool


class UploadedDataset(Model):
    kind: str
    rows: int
    skipped: int
    mapping: str
    unmapped: list[str]
    problems: list[str]
    is_usable: bool


class MatchOut(Model):
    left: list[str]
    right: list[str]
    score: float
    reasons: list[str]
    is_split: bool


class ReconcilingItemOut(Model):
    ref: str
    category: str
    amount: str
    when: str | None
    description: str


class BankReconciliationOut(Model):
    as_at: str
    bank_balance: str
    cash_book_balance: str
    unpresented_cheques: str
    uncleared_deposits: str
    bank_only_movements: str
    adjusted_bank_balance: str
    adjusted_cash_book_balance: str
    residual: str
    is_reconciled: bool
    match_rate: float
    matches: list[MatchOut]
    items: list[ReconcilingItemOut]


class MatchRowOut(Model):
    description: str
    verdict: str
    ordered: str
    received: str
    invoiced: str
    order_price: str | None
    invoice_price: str | None
    quantity_variance: str
    price_variance: str | None
    value_variance: str
    notes: list[str]


class ThreeWayOut(Model):
    rows: list[MatchRowOut]
    exceptions: int
    total_variance: str
    clean_rate: float


class AssessmentOut(Model):
    ref: str
    payee: str
    when: str
    gross_amount: str
    category: str
    section: str
    applicable_rate: str
    required: str
    deducted: str
    variance: str
    finding: str
    workings: str


class WithholdingOut(Model):
    rate_version: str
    assessments: list[AssessmentOut]
    exceptions: int
    under_deducted: str
    over_deducted: str
    total_required: str
    total_deducted: str
    compliance_rate: float


class InputAssessmentOut(Model):
    ref: str
    supplier: str
    when: str
    taxable_value: str
    applicable_rate: str
    claimed: str
    allowable: str
    variance: str
    finding: str
    workings: str


class SalesTaxOut(Model):
    period: str
    rate_version: str
    output_tax: str
    claimed_input_tax: str
    allowable_input_tax: str
    admissible_input_tax: str
    carried_forward: str
    net_payable: str
    over_claimed: str
    assessments: list[InputAssessmentOut]
    exceptions: int


class RiskEntryOut(Model):
    ref: str
    posted_at: str
    effective_date: str
    account_code: str
    amount: str
    user: str
    narration: str
    flags: list[str]
    anomaly_score: float
    risk: float
    explanation: str


class DigitOut(Model):
    digit: int
    observed: int
    expected: float
    observed_proportion: float
    expected_proportion: float
    excess: int


class BenfordOut(Model):
    sample_size: int
    conformity: str
    mad: float
    chi_square: float
    chi_square_critical: float
    is_usable: bool
    is_conforming: bool
    note: str
    digits: list[DigitOut]


class JournalTestOut(Model):
    population: int
    model_used: bool
    note: str
    flagged: int
    by_flag: dict[str, int]
    entries: list[RiskEntryOut]
    benford: BenfordOut


class BankRunIn(Model):
    bank_balance: str = Field(max_length=32)
    cash_book_balance: str = Field(max_length=32)
    as_at: str = ""
    window_days: int = Field(default=5, ge=0, le=30)


class SalesTaxRunIn(Model):
    output_tax: str = Field(max_length=32)


# --- Working files ------------------------------------------------------------


@router.get("/datasets", response_model=list[DatasetOut])
def list_datasets(
    engagement_id: str,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    principal = for_engagement(session, user, engagement_id)
    engagement = service.get(session, principal, engagement_id)
    return [
        DatasetOut(
            kind=item.kind,
            title=item.title,
            describes=item.describes,
            filename=item.filename,
            rows=item.rows,
            problems=item.problems or [],
            mapping=item.mapping,
            uploaded_at=item.uploaded_at,
            is_present=item.is_present,
        )
        for item in workflows.summarise(session, engagement)
    ]


@router.post("/datasets", response_model=UploadedDataset)
async def upload_dataset(
    engagement_id: str,
    kind: str = Form(...),
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    principal = for_engagement(session, user, engagement_id)
    original = file.filename or "upload"

    handle_fd, staged_name = tempfile.mkstemp(suffix=Path(original).suffix[:16])
    os.close(handle_fd)
    staged = Path(staged_name)

    written = 0
    try:
        with staged.open("wb") as handle:
            while chunk := await file.read(CHUNK):
                written += len(chunk)
                if written > LIMITS.max_upload_bytes:
                    raise LimitExceeded(
                        "the upload", f"{LIMITS.max_upload_bytes // 1024 // 1024} MB"
                    )
                handle.write(chunk)

        parsed = workflows.upload_dataset(
            session, principal, engagement_id, kind, staged, original
        )
    finally:
        staged.unlink(missing_ok=True)

    return UploadedDataset(
        kind=parsed.kind.value,
        rows=len(parsed.rows),
        skipped=parsed.skipped,
        mapping=parsed.describe_mapping(),
        unmapped=parsed.unmapped,
        problems=[str(problem) for problem in parsed.problems[:100]],
        is_usable=parsed.is_usable,
    )


@router.get("/datasets/{kind}/expected")
def expected_columns(
    engagement_id: str,
    kind: str,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    """What the uploader should contain. Shown next to the file picker."""
    for_engagement(session, user, engagement_id)
    try:
        spec = SPECS[Kind(kind)]
    except (KeyError, ValueError):
        from ...errors import NotFound

        raise NotFound("working file kind", kind) from None

    return {
        "kind": kind,
        "title": spec.title,
        "describes": spec.describes,
        "columns": [
            {
                "name": item.name,
                "required": item.required,
                "type": item.type.value,
                "recognised_headings": list(item.headers),
            }
            for item in spec.fields
        ],
    }


# --- Module 4 ------------------------------------------------------------------


@router.post("/reconcile/bank", response_model=BankReconciliationOut)
def reconcile_bank(
    engagement_id: str,
    body: BankRunIn,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    principal = for_engagement(session, user, engagement_id)
    result = workflows.reconcile_bank(
        session,
        principal,
        engagement_id,
        bank_balance=body.bank_balance,
        cash_book_balance=body.cash_book_balance,
        as_at=body.as_at,
        window_days=body.window_days,
    )
    return BankReconciliationOut(
        as_at=result.as_at.isoformat(),
        bank_balance=f"{result.bank_balance:.2f}",
        cash_book_balance=f"{result.cash_book_balance:.2f}",
        unpresented_cheques=f"{result.unpresented_cheques:.2f}",
        uncleared_deposits=f"{result.uncleared_deposits:.2f}",
        bank_only_movements=f"{result.bank_only_movements:.2f}",
        adjusted_bank_balance=f"{result.adjusted_bank_balance:.2f}",
        adjusted_cash_book_balance=f"{result.adjusted_cash_book_balance:.2f}",
        residual=f"{result.residual:.2f}",
        is_reconciled=result.is_reconciled,
        match_rate=result.match_rate,
        matches=[
            MatchOut(
                left=list(match.left),
                right=list(match.right),
                score=round(match.score, 3),
                reasons=list(match.reasons),
                is_split=match.is_split,
            )
            for match in result.matching.matches
        ],
        items=[
            ReconcilingItemOut(
                ref=item.entry.ref,
                category=item.category.value,
                amount=f"{item.amount:.2f}",
                when=item.entry.when.isoformat() if item.entry.when else None,
                description=item.entry.description,
            )
            for item in result.items
        ],
    )


# --- Module 6 ------------------------------------------------------------------


@router.post("/reconcile/three-way", response_model=ThreeWayOut)
def three_way(
    engagement_id: str,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    principal = for_engagement(session, user, engagement_id)
    result = workflows.match_three_way(session, principal, engagement_id)
    return ThreeWayOut(
        rows=[
            MatchRowOut(
                description=row.description,
                verdict=row.verdict.value,
                ordered=str(row.ordered),
                received=str(row.received),
                invoiced=str(row.invoiced),
                order_price=str(row.order_price) if row.order_price is not None else None,
                invoice_price=str(row.invoice_price) if row.invoice_price is not None else None,
                quantity_variance=str(row.quantity_variance),
                price_variance=str(row.price_variance) if row.price_variance is not None else None,
                value_variance=f"{row.value_variance:.2f}",
                notes=row.notes,
            )
            for row in result.rows
        ],
        exceptions=len(result.exceptions),
        total_variance=f"{result.total_variance:.2f}",
        clean_rate=result.clean_rate,
    )


# --- Module 5 ------------------------------------------------------------------


@router.post("/tax/withholding", response_model=WithholdingOut)
def withholding(
    engagement_id: str,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    principal = for_engagement(session, user, engagement_id)
    report = workflows.review_withholding(session, principal, engagement_id)
    return WithholdingOut(
        rate_version=report.rate_version,
        exceptions=len(report.exceptions),
        under_deducted=f"{report.under_deducted:.2f}",
        over_deducted=f"{report.over_deducted:.2f}",
        total_required=f"{report.total_required:.2f}",
        total_deducted=f"{report.total_deducted:.2f}",
        compliance_rate=report.compliance_rate,
        assessments=[
            AssessmentOut(
                ref=item.payment.ref,
                payee=item.payment.payee,
                when=item.payment.when.isoformat(),
                gross_amount=f"{item.payment.gross_amount:.2f}",
                category=item.payment.category,
                section=item.section,
                applicable_rate=str(item.applicable_rate),
                required=f"{item.required:.2f}",
                deducted=f"{item.deducted:.2f}",
                variance=f"{item.variance:.2f}",
                finding=item.finding.value,
                workings=item.workings,
            )
            for item in report.assessments
        ],
    )


@router.post("/tax/sales", response_model=SalesTaxOut)
def sales_tax(
    engagement_id: str,
    body: SalesTaxRunIn,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    principal = for_engagement(session, user, engagement_id)
    report = workflows.review_sales_tax(
        session, principal, engagement_id, output_tax=body.output_tax
    )
    return SalesTaxOut(
        period=report.period,
        rate_version=report.rate_version,
        output_tax=f"{report.output_tax:.2f}",
        claimed_input_tax=f"{report.claimed_input_tax:.2f}",
        allowable_input_tax=f"{report.allowable_input_tax:.2f}",
        admissible_input_tax=f"{report.admissible_input_tax:.2f}",
        carried_forward=f"{report.carried_forward:.2f}",
        net_payable=f"{report.net_payable:.2f}",
        over_claimed=f"{report.over_claimed:.2f}",
        exceptions=len(report.exceptions),
        assessments=[
            InputAssessmentOut(
                ref=item.line.ref,
                supplier=item.line.supplier,
                when=item.line.when.isoformat(),
                taxable_value=f"{item.line.taxable_value:.2f}",
                applicable_rate=str(item.applicable_rate),
                claimed=f"{item.claimed:.2f}",
                allowable=f"{item.allowable:.2f}",
                variance=f"{item.variance:.2f}",
                finding=item.finding.value,
                workings=item.workings,
            )
            for item in report.assessments
        ],
    )


# --- Module 8 ------------------------------------------------------------------


@router.post("/analytics/journals", response_model=JournalTestOut)
def journal_tests(
    engagement_id: str,
    top: int = Query(default=50, ge=1, le=500),
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    principal = for_engagement(session, user, engagement_id)
    report, benford = workflows.test_journals(session, principal, engagement_id)

    return JournalTestOut(
        population=report.population,
        model_used=report.model_used,
        note=report.note,
        flagged=len(report.flagged),
        by_flag={flag.value: count for flag, count in report.by_flag.items()},
        entries=[
            RiskEntryOut(
                ref=risk.entry.ref,
                posted_at=risk.entry.posted_at.isoformat(timespec="minutes"),
                effective_date=risk.entry.effective_date.isoformat(),
                account_code=risk.entry.account_code,
                amount=f"{risk.entry.amount:.2f}",
                user=risk.entry.user,
                narration=risk.entry.narration,
                flags=[flag.value for flag in risk.flags],
                anomaly_score=round(risk.anomaly_score, 3),
                risk=round(risk.risk, 3),
                explanation=risk.explanation,
            )
            for risk in report.top(top)
        ],
        benford=BenfordOut(
            sample_size=benford.sample_size,
            conformity=benford.conformity.value,
            mad=round(benford.mad, 5),
            chi_square=round(benford.chi_square, 3),
            chi_square_critical=benford.chi_square_critical,
            is_usable=benford.is_usable,
            is_conforming=benford.is_conforming,
            note=benford.note,
            digits=[
                DigitOut(
                    digit=row.digit,
                    observed=row.observed,
                    expected=round(row.expected_count, 1),
                    observed_proportion=round(row.observed_proportion, 5),
                    expected_proportion=round(row.expected_proportion, 5),
                    excess=row.excess,
                )
                for row in benford.rows
            ],
        ),
    )
