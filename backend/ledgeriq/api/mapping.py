"""Turning engine objects into wire shapes.

Kept separate from the routes so that the projection is testable on its own and
so that a route stays a route.
"""

from __future__ import annotations

from decimal import Decimal

from ..db import Account, AuditEvent
from ..ingest import IngestResult
from ..statements.model import StatementPack
from . import schemas as s


def engagement(row, counts: dict | None = None, role: str | None = None) -> s.EngagementOut:
    counts = counts or {}
    return s.EngagementOut(
        id=row.id,
        client_name=row.client_name,
        period_label=row.period_label,
        period_start=row.period_start,
        period_end=row.period_end,
        standard=row.standard,
        stage=row.stage.value if hasattr(row.stage, "value") else str(row.stage),
        is_finalised=row.is_finalised,
        finalised_at=row.finalised_at.isoformat(timespec="seconds") if row.finalised_at else None,
        your_role=role,
        accounts=counts.get("accounts", 0),
        documents=counts.get("documents", 0),
        entries=counts.get("entries", 0),
    )


def account(row: Account) -> s.AccountOut:
    return s.AccountOut(
        code=row.code,
        name=row.name,
        balance=row.balance,
        unadjusted_balance=row.unadjusted_balance,
        is_subtotal=row.is_subtotal,
        element=row.element,
        line_code=row.line_code,
        confidence=row.confidence,
        classified_by=row.classified_by,
        polarity_note=row.polarity_note,
        source=(
            s.SourceOut(document_id=row.document_id, page=row.page, bbox=row.bbox)
            if row.bbox
            else None
        ),
    )


def trial_balance(engagement) -> s.TrialBalanceOut:
    from ..service import trial_balance_of

    computed = trial_balance_of(engagement, classified=True)
    rows = sorted(engagement.accounts, key=lambda row: row.code)
    return s.TrialBalanceOut(
        period_label=engagement.period_label,
        currency=computed.currency,
        accounts=[account(row) for row in rows],
        total_debits=computed.total_debits,
        total_credits=computed.total_credits,
        parity_delta=computed.parity_delta,
        unclassified=len(computed.unclassified()),
    )


def ingest_result(document, result: IngestResult) -> s.IngestOut:
    plan = result.plan
    suspects = []
    if plan is not None:
        # Every surviving diagnosis, best first -- the reviewer needs the whole
        # candidate set, not the top one dressed up as an answer.
        for diagnosis in plan.diagnoses:
            for repair in diagnosis.repairs:
                suspects.append(
                    s.DiagnosisOut(
                        cell_key=repair.cell_key,
                        label=repair.label,
                        old_value=repair.old_value,
                        new_value=repair.new_value,
                        rationale=repair.rationale,
                        plausibility=repair.plausibility,
                        source=_source(repair.source),
                    )
                )

    return s.IngestOut(
        document_id=document.id,
        filename=document.filename,
        backend=result.backend,
        pages=result.pages,
        rows=len(result.trial_balance),
        columns=result.roles.describe(),
        parity_delta=result.trial_balance.parity_delta,
        violations=[str(v) for v in result.violations],
        escalations=[str(e) for e in result.escalations],
        skipped_rows=result.skipped_rows,
        notes=result.notes,
        candidates=[
            s.SheetOut(
                sheet=c.sheet,
                describes=c.describes,
                rows=c.rows,
                debits=Decimal(str(round(c.debits, 2))),
                credits=Decimal(str(round(c.credits, 2))),
                balanced=c.balanced,
            )
            # One candidate is not a choice; it is just the document.
            for c in (result.candidates if len(result.candidates) > 1 else [])
        ],
        ambiguous=bool(plan and plan.is_ambiguous),
        suspects=suspects,
    )


def _source(ref) -> s.SourceOut | None:
    if ref is None:
        return None
    return s.SourceOut(document_id=ref.document_id, page=ref.page, bbox=list(ref.bbox))


def classification(result) -> s.ClassifyOut:
    return s.ClassifyOut(
        coverage=result.coverage,
        unresolved=len(result.unresolved),
        reclassified=len(result.reclassified),
        decisions=[
            s.DecisionOut(
                account_code=decision.account_code,
                account_name=decision.account_name,
                line_code=decision.line_code,
                confidence=decision.confidence,
                method=decision.method,
                polarity_note=decision.polarity_note,
                needs_review=decision.needs_review,
                alternatives=[str(alternative) for alternative in decision.alternatives],
            )
            for decision in result.decisions
        ],
    )


def pack(compiled) -> s.PackOut:
    document: StatementPack = compiled.pack
    return s.PackOut(
        entity_name=document.entity_name,
        period_label=document.period_label,
        standard=document.standard,
        currency=document.currency,
        exceptions=document.exceptions,
        is_issuable=document.is_issuable,
        statements=[_statement(statement) for statement in document.statements],
        notes=[_note(note) for note in document.notes],
        entries=[
            s.JournalEntryOut(
                ref=entry.ref,
                date=entry.date,
                narration=entry.narration,
                workings=entry.workings,
                lines=[
                    s.JournalLineOut(
                        account=line.account_code,
                        name=line.narration,
                        side=line.side.value,
                        amount=f"{line.amount:.2f}",
                    )
                    for line in entry.lines
                ],
            )
            for entry in compiled.adjustment_run.entries
        ],
    )


def _statement(statement) -> s.StatementOut:
    return s.StatementOut(
        key=statement.key,
        title=statement.title,
        subtitle=statement.subtitle,
        sections=[
            s.SectionOut(
                title=section.title,
                total_caption=section.total_caption,
                total=section.total,
                lines=[_line(line) for line in section.lines],
            )
            for section in statement.sections
        ],
        footer=[_line(line) for line in statement.footer],
    )


def _line(line) -> s.StatementLineOut:
    return s.StatementLineOut(
        line_code=line.line_code,
        caption=line.caption,
        current=line.current,
        prior=line.prior,
        note_number=line.note_number,
        indent=line.indent,
        emphasis=line.emphasis,
        is_computed=line.is_computed,
    )


def _note(note) -> s.NoteOut:
    return s.NoteOut(
        number=note.number,
        title=note.title,
        narrative=note.narrative,
        line_codes=list(note.line_codes),
        rows=[
            s.NoteRowOut(
                caption=row.caption,
                current=row.current,
                prior=row.prior,
                indent=row.indent,
                emphasis=row.emphasis,
            )
            for row in note.rows
        ],
        matrix_headings=list(note.matrix_headings),
        matrix=[
            [cell if isinstance(cell, str) else f"{cell:.2f}" for cell in row]
            for row in note.matrix
        ],
    )


def ratios(review) -> list[s.RatioOut]:
    return [
        s.RatioOut(
            name=ratio.name,
            current=ratio.current,
            prior=ratio.prior,
            unit=ratio.unit,
            basis=ratio.basis,
            direction=ratio.direction.value,
            is_flagged=ratio.is_flagged,
        )
        for ratio in review
    ]


def audit_event(event: AuditEvent) -> s.AuditEventOut:
    return s.AuditEventOut(
        at=event.at.isoformat(timespec="seconds"),
        action=event.action,
        detail=event.detail,
        actor_name=event.actor_name,
        correlation_id=event.correlation_id,
    )
