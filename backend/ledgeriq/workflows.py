"""The engagement work that is not statement compilation.

Bank reconciliation, three-way matching, tax review and journal testing all
follow the same shape: take one or more uploaded datasets, run a module over
them, and return a report. None of them writes to the ledger -- they produce
findings a person acts on -- so none of them needs the engagement lock, and all
of them are safe to run on a finalised file.

Each returns its result rather than storing it, for the same reason the
statements are recompiled every time: a stored reconciliation and a changed
cash book disagree silently, and the disagreement is invisible.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import analytics, datasets, recon
from .auth.permissions import Action, Principal
from .datasets import Kind
from .db import Dataset, Engagement
from .errors import NotFound, TooManyRows, ValidationError
from .ingest.backends.base import choose
from .ingest.tables import extract
from .limits import LIMITS
from .logs import timed
from .money import ZERO, money
from .safety import accept
from .tax import Payment
from .tax import review as withholding_review
from .tax.sales_tax import PurchaseLine
from .tax.sales_tax import review as sales_tax_review

log = logging.getLogger(__name__)


@dataclass(slots=True)
class DatasetSummary:
    kind: str
    title: str
    describes: str
    filename: str = ""
    rows: int = 0
    problems: list[str] = None
    mapping: str = ""
    uploaded_at: str = ""

    @property
    def is_present(self) -> bool:
        return self.rows > 0


# --- Uploading a working file ------------------------------------------------


def upload_dataset(
    session: Session,
    principal: Principal,
    engagement_id: str,
    kind: str,
    source: Path,
    filename: str,
) -> datasets.Parsed:
    """Read a working file and store its parsed rows against the engagement."""
    from . import service

    service._authorise(session, principal, engagement_id, Action.UPLOAD_DOCUMENT)

    try:
        dataset_kind = Kind(kind)
    except ValueError as exc:
        raise ValidationError(
            f"unknown working file {kind!r}",
            detail=f"expected one of {', '.join(k.value for k in Kind)}",
        ) from exc

    checked = accept(Path(source), filename)
    backend = choose(Path(source), allow_vision=False)
    document = backend.read(Path(source), engagement_id)

    tables = extract(document)
    if not tables:
        from .errors import NoTableFound

        raise NoTableFound(checked.original_name)

    with timed("dataset.parse", log, engagement_id=engagement_id, kind=kind):
        parsed = datasets.read(max(tables, key=len), dataset_kind)

    if len(parsed.rows) > LIMITS.max_ledger_entries:
        raise TooManyRows(
            datasets.SPECS[dataset_kind].title, LIMITS.max_ledger_entries, len(parsed.rows)
        )

    record = session.scalar(
        select(Dataset).where(Dataset.engagement_id == engagement_id, Dataset.kind == kind)
    )
    if record is None:
        record = Dataset(engagement_id=engagement_id, kind=kind)
        session.add(record)

    record.filename = checked.original_name[:400]
    record.rows = datasets.serialise(parsed.rows)
    record.mapping = parsed.mapping
    # Truncated: a file with ten thousand bad rows produces a report nobody
    # reads, and the count is what matters after the first few examples.
    record.problems = [str(problem) for problem in parsed.problems[:100]]

    service.record(
        session,
        engagement_id,
        "dataset.uploaded",
        f"{datasets.SPECS[dataset_kind].title}: {len(parsed.rows)} row(s)"
        + (f", {len(parsed.problems)} problem(s)" if parsed.problems else ""),
        {"kind": kind, "unmapped": parsed.unmapped},
        principal=principal,
    )
    session.commit()
    return parsed


def dataset_rows(session: Session, engagement_id: str, kind: Kind) -> list[dict]:
    record = session.scalar(
        select(Dataset).where(Dataset.engagement_id == engagement_id, Dataset.kind == kind.value)
    )
    if record is None or not record.rows:
        raise NotFound(datasets.SPECS[kind].title.lower())
    return datasets.deserialise(record.rows, kind)


def summarise(session: Session, engagement: Engagement) -> list[DatasetSummary]:
    """What has been supplied and what is still missing."""
    stored = {record.kind: record for record in engagement.datasets}
    out = []
    for kind, spec in datasets.SPECS.items():
        record = stored.get(kind.value)
        out.append(
            DatasetSummary(
                kind=kind.value,
                title=spec.title,
                describes=spec.describes,
                filename=record.filename if record else "",
                rows=record.row_count if record else 0,
                problems=list(record.problems or []) if record else [],
                mapping=", ".join(sorted((record.mapping or {}).keys())) if record else "",
                uploaded_at=record.uploaded_at.isoformat(timespec="seconds") if record else "",
            )
        )
    return out


# --- Module 4: bank reconciliation -------------------------------------------


def reconcile_bank(
    session: Session,
    principal: Principal,
    engagement_id: str,
    *,
    bank_balance: str,
    cash_book_balance: str,
    as_at: str = "",
    window_days: int = recon.bank.CLEARING_WINDOW_DAYS,
):
    from . import service

    engagement = service._authorise(session, principal, engagement_id, Action.RUN_RECONCILIATION)

    bank = _entries(dataset_rows(session, engagement_id, Kind.BANK_STATEMENT), "BK")
    cash = _entries(dataset_rows(session, engagement_id, Kind.CASH_BOOK), "CB")

    for label, rows in (("bank statement", bank), ("cash book", cash)):
        if len(rows) > LIMITS.max_reconciliation_entries:
            raise TooManyRows(f"the {label}", LIMITS.max_reconciliation_entries, len(rows))

    reporting_date = (
        datasets.parse_date(as_at) if as_at else date.fromisoformat(engagement.period_end)
    )
    if reporting_date is None:
        raise ValidationError("that is not a valid reconciliation date", detail=as_at)

    with timed("reconcile.bank", log, engagement_id=engagement_id, entries=len(bank) + len(cash)):
        result = recon.reconcile(
            bank,
            cash,
            as_at=reporting_date,
            bank_balance=_amount(bank_balance, "the bank balance"),
            cash_book_balance=_amount(cash_book_balance, "the cash book balance"),
            window_days=max(0, min(window_days, 30)),
        )

    service.record(
        session,
        engagement_id,
        "reconciliation.bank",
        f"{len(result.matching.matches)} matched, {len(result.items)} outstanding, "
        f"residual {result.residual}",
        principal=principal,
    )
    session.commit()
    return result


def _entries(rows: list[dict], prefix: str) -> list[recon.Entry]:
    return [
        recon.Entry(
            ref=(row.get("ref") or f"{prefix}-{index}")[:40],
            amount=row.get("amount") or ZERO,
            when=row.get("when"),
            description=row.get("description") or "",
        )
        for index, row in enumerate(rows, start=1)
    ]


# --- Module 6: three-way matching --------------------------------------------


def match_three_way(session: Session, principal: Principal, engagement_id: str):
    from . import service

    service._authorise(session, principal, engagement_id, Action.RUN_RECONCILIATION)

    invoice = _line_items(dataset_rows(session, engagement_id, Kind.SUPPLIER_INVOICES))
    order = _line_items(dataset_rows(session, engagement_id, Kind.PURCHASE_ORDERS))
    receipt = _line_items(dataset_rows(session, engagement_id, Kind.GOODS_RECEIVED))

    total = len(invoice) + len(order) + len(receipt)
    if total > LIMITS.max_reconciliation_entries:
        raise TooManyRows("the procurement documents", LIMITS.max_reconciliation_entries, total)

    with timed("reconcile.threeway", log, engagement_id=engagement_id, lines=total):
        result = recon.match(invoice, order, receipt)

    service.record(
        session,
        engagement_id,
        "reconciliation.three_way",
        f"{len(result.exceptions)} exception(s), variance {result.total_variance}",
        principal=principal,
    )
    session.commit()
    return result


def _line_items(rows: list[dict]) -> list[recon.LineItem]:
    return [
        recon.LineItem(
            ref=(row.get("ref") or f"L-{index}")[:40],
            description=row.get("description") or "",
            quantity=row.get("quantity") or ZERO,
            unit=row.get("unit") or "each",
            unit_price=row.get("unit_price") or ZERO,
        )
        for index, row in enumerate(rows, start=1)
    ]


# --- Module 5: tax ------------------------------------------------------------


def review_withholding(session: Session, principal: Principal, engagement_id: str):
    from . import service

    engagement = service._authorise(session, principal, engagement_id, Action.RUN_RECONCILIATION)
    rows = dataset_rows(session, engagement_id, Kind.PAYMENT_REGISTER)

    payments = [
        Payment(
            ref=(row.get("ref") or f"PV-{index}")[:40],
            payee=row.get("payee") or "",
            payee_ntn=row.get("payee_ntn") or "",
            when=row["when"],
            gross_amount=row.get("gross_amount") or ZERO,
            category=(row.get("category") or "goods").strip().lower(),
            tax_deducted=row.get("tax_deducted") or ZERO,
            payee_is_company=bool(row.get("payee_is_company")),
            payee_on_active_list=bool(row.get("payee_on_active_list", True)),
        )
        for index, row in enumerate(rows, start=1)
        if row.get("when")
    ]

    with timed("tax.withholding", log, engagement_id=engagement_id, payments=len(payments)):
        report = withholding_review(
            payments,
            period_start=date.fromisoformat(engagement.period_start),
            period_end=date.fromisoformat(engagement.period_end),
        )

    service.record(
        session,
        engagement_id,
        "tax.withholding",
        f"{len(report.exceptions)} exception(s), under-deducted {report.under_deducted}",
        principal=principal,
    )
    session.commit()
    return report


def review_sales_tax(
    session: Session, principal: Principal, engagement_id: str, *, output_tax: str
):
    from . import service

    engagement = service._authorise(session, principal, engagement_id, Action.RUN_RECONCILIATION)
    rows = dataset_rows(session, engagement_id, Kind.PURCHASE_REGISTER)

    purchases = [
        PurchaseLine(
            ref=(row.get("ref") or f"PI-{index}")[:40],
            supplier=row.get("supplier") or "",
            supplier_strn=row.get("supplier_strn") or "",
            when=row["when"],
            taxable_value=row.get("taxable_value") or ZERO,
            input_tax_claimed=row.get("input_tax_claimed") or ZERO,
            rate_code=(row.get("rate_code") or "standard").strip().lower(),
            has_tax_invoice=bool(row.get("has_tax_invoice", True)),
        )
        for index, row in enumerate(rows, start=1)
        if row.get("when")
    ]

    with timed("tax.sales", log, engagement_id=engagement_id, lines=len(purchases)):
        report = sales_tax_review(
            purchases,
            period=engagement.period_label,
            output_tax=_amount(output_tax, "the output tax"),
        )

    service.record(
        session,
        engagement_id,
        "tax.sales",
        f"{len(report.exceptions)} exception(s), over-claimed {report.over_claimed}",
        principal=principal,
    )
    session.commit()
    return report


# --- Module 8: journal entry testing -----------------------------------------


def test_journals(session: Session, principal: Principal, engagement_id: str):
    from . import service

    engagement = service._authorise(session, principal, engagement_id, Action.RUN_RECONCILIATION)
    rows = dataset_rows(session, engagement_id, Kind.GENERAL_LEDGER)

    if len(rows) > LIMITS.max_anomaly_entries:
        raise TooManyRows("the general ledger", LIMITS.max_anomaly_entries, len(rows))

    entries = [
        analytics.LedgerEntry(
            ref=(row.get("ref") or f"JV-{index}")[:40],
            posted_at=row["posted_at"],
            effective_date=row["effective_date"],
            account_code=row.get("account_code") or "",
            amount=row.get("amount") or ZERO,
            user=row.get("user") or "",
            narration=row.get("narration") or "",
        )
        for index, row in enumerate(rows, start=1)
        if row.get("posted_at") and row.get("effective_date")
    ]

    with timed("analytics.journals", log, engagement_id=engagement_id, entries=len(entries)):
        report = analytics.journal_review(
            entries, period_end=date.fromisoformat(engagement.period_end)
        )
        benford = analytics.benford.test([entry.amount for entry in entries])

    service.record(
        session,
        engagement_id,
        "analytics.journals",
        f"{len(report.flagged)} flagged of {report.population}; Benford {benford.conformity.value}",
        principal=principal,
    )
    session.commit()
    return report, benford


# --- Shared -------------------------------------------------------------------


def _amount(value: str, what: str) -> Decimal:
    try:
        return money(str(value))
    except Exception as exc:  # noqa: BLE001 - any parse failure is the same to the caller
        raise ValidationError(f"{what} is not a valid amount", detail=str(value)) from exc
