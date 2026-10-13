"""Engagement orchestration.

The API routes are deliberately thin; this is where the modules are wired
together in the order the pipeline runs. Keeping it out of the routes means the
same flow can be driven from a test, a script or a scheduled job without a
running server -- and, more importantly, that those callers cannot bypass the
permission checks by not being an HTTP request.

Three invariants this module is responsible for:

* **Permission is checked here, not in the route.** A route that forgets is a
  vulnerability; a service function that forgets is caught by its own tests.
* **Every mutation commits before it returns.** FastAPI tears a dependency down
  *after* the response is sent, so a transaction committed there is
  acknowledged to the client before it is durable, and the next request can
  fail to see a row the client has already been told exists.
* **Nothing computed is cached.** The adjusted trial balance, the statements
  and the notes are rebuilt from stored inputs every time. That trades a little
  CPU for the guarantee that the screen and the export cannot disagree.
"""

from __future__ import annotations

import logging
import re
import shutil
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import adjustments as adj
from . import locking
from .adjustments.schedules import DepreciationSchedule, depreciate
from .analytics import ratio_review
from .auth.permissions import MUTATING, Action, Principal
from .coa import build_matcher, normalise
from .coa import load as load_taxonomy
from .config import settings
from .db import Account, AuditEvent, Document, Engagement, JournalEntry, Schedule, Stage
from .errors import (
    EngagementFinalised,
    NoTableFound,
    NotFound,
    NotIssuable,
    TooManyRows,
    ValidationError,
)
from .export import build as build_workbook
from .ingest import ingest
from .ledger import Account as LedgerAccount
from .ledger import SourceRef, TrialBalance, TrialBalanceLine
from .limits import LIMITS, page_size
from .logs import correlation_id, timed
from .money import money
from .safety import accept, within
from .statements import EntityProfile, attach_notes, compile_pack
from .statements.model import StatementPack

log = logging.getLogger(__name__)

_matcher_cache: dict[str, object] = {}

SCHEDULE_KINDS = frozenset({"fixed_assets", "prepayments", "accruals", "debtors", "entity"})


@dataclass(slots=True)
class CompiledEngagement:
    """Everything the workspace needs, rebuilt from stored state."""

    engagement: Engagement
    unadjusted: TrialBalance
    adjustment_run: adj.AdjustmentRun
    pack: StatementPack
    depreciation: DepreciationSchedule | None


# --- Guards -----------------------------------------------------------------


def _authorise(
    session: Session, principal: Principal, engagement_id: str, action: Action
) -> Engagement:
    """Load the engagement, prove the caller may act on it, and return it.

    A caller with no role on the engagement is told it does not exist rather
    than that they are forbidden. The difference matters: a firm's client list
    is itself confidential, and "forbidden" confirms the client exists to
    anyone who can guess an id.
    """
    engagement = session.get(Engagement, engagement_id)
    if engagement is None or principal.engagement_role is None:
        raise NotFound("engagement", engagement_id)

    principal.require(action)
    if action in MUTATING and engagement.is_finalised:
        raise EngagementFinalised(engagement_id)
    return engagement


def record(
    session: Session,
    engagement_id: str,
    action: str,
    detail: str = "",
    payload=None,
    principal: Principal | None = None,
) -> None:
    session.add(
        AuditEvent(
            engagement_id=engagement_id,
            action=action,
            detail=detail,
            payload=payload,
            actor_id=principal.user_id if principal else "",
            actor_name=principal.display_name if principal else "system",
            correlation_id=correlation_id.get(),
        )
    )


# --- Engagement lifecycle ---------------------------------------------------


def create_engagement(
    session: Session,
    principal: Principal,
    *,
    client_name: str,
    period_label: str,
    period_start: str,
    period_end: str,
    standard: str = "",
) -> Engagement:
    """Create an engagement. The creator becomes its first partner.

    Someone has to be able to sign the file off, and an engagement nobody can
    reach is a support call.
    """
    from .auth.permissions import Role
    from .auth.service import add_member

    client_name = _single_line(client_name, "client name")
    if not client_name:
        raise ValidationError("a client name is required")
    if len(client_name) > 200:
        raise ValidationError("that client name is too long", detail="200 characters maximum")

    start, end = _period(period_start, period_end)
    resolved = standard or settings().taxonomy
    try:
        load_taxonomy(resolved)
    except FileNotFoundError as exc:
        raise ValidationError(f"unknown reporting standard {resolved!r}", detail=str(exc)) from exc

    engagement = Engagement(
        client_name=client_name,
        period_label=_single_line(period_label, "period label")[:60] or f"FY{end.year}",
        period_start=start.isoformat(),
        period_end=end.isoformat(),
        standard=resolved,
        created_by=principal.user_id,
    )
    session.add(engagement)
    session.flush()

    add_member(session, engagement.id, principal.user_id, Role.PARTNER, added_by=principal.user_id)
    record(session, engagement.id, "engagement.created", client_name, principal=principal)
    session.commit()
    log.info("engagement created", extra={"engagement_id": engagement.id})
    return engagement


# Everything openpyxl refuses to put in a cell, plus DEL.
#
# Anything Python counts as whitespace never reaches this pattern: `str.split()`
# below has already collapsed it to single spaces, which covers tab, newline,
# carriage return and also vertical tab and form feed. That is deliberate -- a
# name is one line, and a character that can be safely normalised should be,
# not turned into an error someone has to act on.
_ILLEGAL_IN_A_CELL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _single_line(value: str, what: str) -> str:
    """Normalise a free-text name, and refuse what cannot be written down.

    This exists because of where the failure used to surface. A client name
    carrying a control character -- routine when one is pasted out of a PDF or
    a legacy system -- was accepted here, survived the whole engagement, and
    then broke `openpyxl` at the very last step. The export returned 500 every
    time, so the engagement reached the end of the work and could never produce
    the one thing it exists to produce, with no way back through the interface.

    Rejecting at the boundary keeps that failure a sentence at creation time
    instead of a dead end at delivery.
    """
    text = " ".join((value or "").split())
    if _ILLEGAL_IN_A_CELL.search(text):
        raise ValidationError(
            f"that {what} contains characters that cannot be written to a document",
            detail="remove any control characters, then try again",
        )
    return text


def _period(start: str, end: str) -> tuple[date, date]:
    try:
        opened, closed = date.fromisoformat(start), date.fromisoformat(end)
    except (ValueError, TypeError) as exc:
        raise ValidationError(
            "the period dates must be written as YYYY-MM-DD", detail=f"{start!r} to {end!r}"
        ) from exc

    if closed <= opened:
        raise ValidationError("the period must end after it starts", detail=f"{start} to {end}")
    if (closed - opened).days > 731:
        raise ValidationError(
            "a reporting period longer than two years is not supported",
            detail=f"{(closed - opened).days} days",
        )
    return opened, closed


def get(session: Session, principal: Principal, engagement_id: str) -> Engagement:
    return _authorise(session, principal, engagement_id, Action.VIEW_ENGAGEMENT)


def list_engagements(session: Session, principal: Principal) -> list[Engagement]:
    """Only what this person is on. Not a filtered view of everything."""
    from .db import Membership

    return list(
        session.scalars(
            select(Engagement)
            .join(Membership, Membership.engagement_id == Engagement.id)
            .where(Membership.user_id == principal.user_id)
            .order_by(Engagement.created_at.desc())
        )
    )


def finalise(session: Session, principal: Principal, engagement_id: str) -> Engagement:
    """Sign the file off. Everything that changes a figure is refused after this."""
    engagement = session.get(Engagement, engagement_id)
    if engagement is None or principal.engagement_role is None:
        raise NotFound("engagement", engagement_id)
    principal.require(Action.FINALISE_ENGAGEMENT)

    if engagement.is_finalised:
        raise EngagementFinalised(engagement_id)

    compiled = _compile(session, engagement)
    if not compiled.pack.is_issuable:
        raise NotIssuable(compiled.pack.exceptions)

    engagement.finalised_at = datetime.now(UTC).replace(tzinfo=None)
    engagement.finalised_by = principal.user_id
    engagement.stage = Stage.FINALISED
    record(
        session,
        engagement_id,
        "engagement.finalised",
        f"signed off by {principal.display_name}",
        principal=principal,
    )
    session.commit()
    log.info("engagement finalised", extra={"engagement_id": engagement_id})
    return engagement


def reopen(session: Session, principal: Principal, engagement_id: str, reason: str) -> Engagement:
    """Undo a sign-off. Requires a reason, which goes in the audit trail."""
    engagement = session.get(Engagement, engagement_id)
    if engagement is None or principal.engagement_role is None:
        raise NotFound("engagement", engagement_id)
    principal.require(Action.REOPEN_ENGAGEMENT)

    if not engagement.is_finalised:
        raise ValidationError("that engagement is not finalised")
    if not (reason or "").strip():
        raise ValidationError("a reason is required to reopen a signed file")

    engagement.finalised_at = None
    engagement.finalised_by = ""
    engagement.stage = Stage.COMPILED
    record(session, engagement_id, "engagement.reopened", reason.strip()[:500], principal=principal)
    session.commit()
    log.warning("engagement reopened", extra={"engagement_id": engagement_id})
    return engagement


def delete_engagement(session: Session, principal: Principal, engagement_id: str) -> None:
    engagement = _authorise(session, principal, engagement_id, Action.DELETE_ENGAGEMENT)
    if engagement.is_finalised:
        raise EngagementFinalised(engagement_id)

    client_name = engagement.client_name
    # Uploaded documents outlive the rows that point at them unless removed.
    folder = settings().uploads_dir / engagement_id
    if folder.exists():
        shutil.rmtree(folder, ignore_errors=True)

    session.delete(engagement)
    record(session, engagement_id, "engagement.deleted", client_name, principal=principal)
    session.commit()
    log.warning("engagement deleted", extra={"engagement_id": engagement_id})


def history(
    session: Session, principal: Principal, engagement_id: str, *, limit: int | None = None
) -> list[AuditEvent]:
    _authorise(session, principal, engagement_id, Action.VIEW_AUDIT_TRAIL)
    return list(
        session.scalars(
            select(AuditEvent)
            .where(AuditEvent.engagement_id == engagement_id)
            .order_by(AuditEvent.at.desc())
            .limit(page_size(limit))
        )
    )


# --- Ingestion --------------------------------------------------------------


def add_document(
    session: Session,
    principal: Principal,
    engagement_id: str,
    source: Path,
    filename: str,
    sheet: str | None = None,
) -> tuple[Document, object]:
    """Validate the upload, read it, and replace the trial balance with what it says.

    ``sheet`` names which worksheet to read. A workbook can hold several trial
    balances -- three companies, or two years of one -- and which of them is
    *this* engagement is a question only the person who prepared the file can
    answer. Left unset, the reader chooses and reports what it chose.
    """
    engagement = _authorise(session, principal, engagement_id, Action.UPLOAD_DOCUMENT)
    checked = accept(Path(source), filename)

    with locking.held(session, engagement_id, operation="ingest", holder=principal.email):
        folder = settings().uploads_dir / engagement_id
        folder.mkdir(parents=True, exist_ok=True)
        stored = within(folder, checked.filename)

        if Path(source).resolve() != stored:
            shutil.copyfile(source, stored)

        try:
            with timed("ingest", log, engagement_id=engagement_id):
                result = ingest(
                    stored,
                    period_label=engagement.period_label,
                    allow_vision=settings().allow_vision,
                    sheet=sheet,
                )
            if len(result.trial_balance) > LIMITS.max_accounts:
                raise TooManyRows(
                    "the trial balance", LIMITS.max_accounts, len(result.trial_balance)
                )

            # A document the reader made nothing of must not be allowed through.
            #
            # `_replace_accounts` is wholesale by design, and rightly so -- an
            # account missing from a new export has genuinely gone. But that
            # makes an empty result destructive: uploading a covering letter, or
            # any file whose columns were not recognised, replaced a mapped
            # chart of accounts with nothing and answered 200. The escalation
            # said "no readable rows" while the work was already lost.
            #
            # Refusing here costs nothing: there is no reading of a zero-row
            # trial balance under which discarding the previous one is what the
            # user meant.
            if not result.trial_balance:
                raise NoTableFound(checked.original_name)
        except Exception:
            # Do not leave a file behind that no row points at.
            stored.unlink(missing_ok=True)
            raise

        document = Document(
            engagement_id=engagement_id,
            filename=checked.original_name[:400],
            stored_path=str(stored),
            backend=result.backend,
            pages=result.pages,
        )
        session.add(document)
        session.flush()

        _replace_accounts(session, engagement, result.trial_balance, document.id)
        engagement.stage = Stage.INGESTED
        record(
            session,
            engagement_id,
            "document.ingested",
            f"{checked.original_name} via {result.backend}: {len(result.trial_balance)} rows",
            {
                "escalations": [str(e) for e in result.escalations],
                "skipped": result.skipped_rows[:50],
                "columns": result.roles.describe(),
                "backend": result.backend,
                "sheet": sheet or "",
            },
            principal=principal,
        )
        session.commit()

    return document, result


def _replace_accounts(
    session: Session, engagement: Engagement, trial_balance: TrialBalance, document_id: str
) -> None:
    """A new trial balance replaces the old one wholesale.

    Merging would be worse: an account that has disappeared from the client's
    export has genuinely gone, and carrying it forward silently reinstates a
    balance the client has removed.
    """
    for existing in list(engagement.accounts):
        session.delete(existing)
    session.flush()

    seen: set[str] = set()
    for line in trial_balance:
        code = line.account.code
        if code in seen:
            # Two rows with the same code cannot both be stored, and picking one
            # silently would lose a balance. Suffix, and let the reviewer see both.
            suffix = 2
            while f"{code}.{suffix}" in seen:
                suffix += 1
            code = f"{code}.{suffix}"
        seen.add(code)

        session.add(
            Account(
                engagement_id=engagement.id,
                code=code[:40],
                name=line.account.name[:300],
                unadjusted_balance=line.balance,
                is_subtotal=line.is_subtotal,
                document_id=document_id,
                page=line.source.page if line.source else None,
                bbox=list(line.source.bbox) if line.source else None,
            )
        )
    session.flush()


def correct_balance(
    session: Session,
    principal: Principal,
    engagement_id: str,
    code: str,
    value,
    reason: str,
) -> Account:
    """Apply a reviewed correction, keeping the original read intact."""
    _authorise(session, principal, engagement_id, Action.CORRECT_BALANCE)

    if not (reason or "").strip():
        raise ValidationError("a reason is required for a correction")

    try:
        corrected = money(value if isinstance(value, Decimal | int | str) else str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError("that is not a valid amount", detail=str(value)) from exc

    account = session.scalar(
        select(Account).where(Account.engagement_id == engagement_id, Account.code == code)
    )
    if account is None:
        raise NotFound("account", code)

    before = account.balance
    if before == corrected:
        return account

    account.corrected_balance = corrected
    record(
        session,
        engagement_id,
        "balance.corrected",
        f"{code}: {reason.strip()[:300]}",
        {"code": code, "from": str(before), "to": str(corrected)},
        principal=principal,
    )
    session.commit()
    return account


def revert_correction(
    session: Session, principal: Principal, engagement_id: str, code: str
) -> Account:
    """Put a figure back to what the document actually said."""
    _authorise(session, principal, engagement_id, Action.CORRECT_BALANCE)

    account = session.scalar(
        select(Account).where(Account.engagement_id == engagement_id, Account.code == code)
    )
    if account is None:
        raise NotFound("account", code)
    if account.corrected_balance is None:
        return account

    record(
        session,
        engagement_id,
        "balance.reverted",
        f"{code} restored to the extracted figure",
        {
            "code": code,
            "from": str(account.corrected_balance),
            "to": str(account.unadjusted_balance),
        },
        principal=principal,
    )
    account.corrected_balance = None
    session.commit()
    return account


# --- Classification ---------------------------------------------------------


def classify(session: Session, principal: Principal, engagement_id: str):
    engagement = _authorise(session, principal, engagement_id, Action.CLASSIFY_ACCOUNTS)
    taxonomy = load_taxonomy(engagement.standard)

    with timed("classify", log, engagement_id=engagement_id):
        result = normalise(
            trial_balance_of(engagement),
            taxonomy=taxonomy,
            matcher=matcher_for(engagement.standard),
        )

    by_code = {account.code: account for account in engagement.accounts}
    for decision in result.decisions:
        account = by_code.get(decision.account_code)
        if account is None:
            continue
        # A hand-mapped account is not overwritten by the matcher. Someone has
        # already decided, and re-running the mapping must not undo that.
        if account.classified_by == "manual":
            continue

        line = taxonomy.get(decision.line_code) if decision.line_code else None
        account.line_code = decision.line_code
        account.element = line.element.value if line else None
        account.confidence = decision.confidence
        account.classified_by = decision.method
        account.polarity_note = decision.polarity_note[:300]

    engagement.stage = Stage.CLASSIFIED
    record(
        session,
        engagement_id,
        "accounts.classified",
        f"{result.coverage:.0%} of accounts mapped, {len(result.for_review)} for review",
        principal=principal,
    )
    session.commit()
    return result


def reclassify_account(
    session: Session, principal: Principal, engagement_id: str, code: str, line_code: str
) -> Account:
    """Override the matcher for one account.

    Recorded as hand-mapped, which both stops the confidence column apologising
    for a decision a person has already made and protects it from the next run.
    """
    engagement = _authorise(session, principal, engagement_id, Action.CLASSIFY_ACCOUNTS)
    taxonomy = load_taxonomy(engagement.standard)

    line = taxonomy.get(line_code)
    if line is None:
        raise ValidationError(f"unknown reporting line {line_code!r}")

    account = session.scalar(
        select(Account).where(Account.engagement_id == engagement_id, Account.code == code)
    )
    if account is None:
        raise NotFound("account", code)

    previous = account.line_code
    account.line_code = line.code
    account.element = line.element.value
    account.confidence = 1.0
    account.classified_by = "manual"
    account.polarity_note = ""

    record(
        session,
        engagement_id,
        "account.reclassified",
        f"{code}: {previous or 'unmapped'} -> {line.code}",
        principal=principal,
    )
    session.commit()
    return account


def matcher_for(standard: str):
    if standard not in _matcher_cache:
        _matcher_cache[standard] = build_matcher(
            load_taxonomy(standard), semantic=settings().semantic_matching
        )
    return _matcher_cache[standard]


# --- Schedules and adjustments ----------------------------------------------


def set_schedule(
    session: Session, principal: Principal, engagement_id: str, kind: str, payload: list
) -> Schedule:
    _authorise(session, principal, engagement_id, Action.EDIT_SCHEDULES)

    if kind not in SCHEDULE_KINDS:
        raise ValidationError(
            f"unknown schedule {kind!r}",
            detail=f"expected one of {', '.join(sorted(SCHEDULE_KINDS))}",
        )
    if not isinstance(payload, list):
        raise ValidationError("a schedule must be a list of rows")
    if len(payload) > LIMITS.max_accounts:
        raise TooManyRows(f"the {kind} schedule", LIMITS.max_accounts, len(payload))

    # Parsed now rather than at compile time, so a bad row is reported against
    # the form the user is looking at instead of surfacing three screens later.
    _validate_schedule(kind, payload)

    schedule = session.scalar(
        select(Schedule).where(Schedule.engagement_id == engagement_id, Schedule.kind == kind)
    )
    if schedule is None:
        schedule = Schedule(engagement_id=engagement_id, kind=kind)
        session.add(schedule)
    schedule.payload = payload

    record(
        session,
        engagement_id,
        "schedule.updated",
        f"{kind}: {len(payload)} row(s)",
        principal=principal,
    )
    session.commit()
    return schedule


def _validate_schedule(kind: str, payload: list) -> None:
    builders = {
        "fixed_assets": _fixed_asset,
        "prepayments": _prepayment,
        "accruals": _accrual,
        "debtors": _debtor,
    }
    build = builders.get(kind)
    if build is None:
        return
    for index, row in enumerate(payload, start=1):
        if not isinstance(row, dict):
            raise ValidationError(f"row {index} of the {kind} schedule is not a record")
        try:
            build(row)
        except (KeyError, ValueError, TypeError, InvalidOperation) as exc:
            raise ValidationError(
                f"row {index} of the {kind} schedule could not be read", detail=str(exc)
            ) from exc


def schedules_of(engagement: Engagement) -> dict[str, list]:
    return {schedule.kind: schedule.payload for schedule in engagement.schedules}


def compile_engagement(
    session: Session, principal: Principal, engagement_id: str
) -> CompiledEngagement:
    """Rebuild everything downstream of the stored inputs."""
    engagement = _authorise(session, principal, engagement_id, Action.VIEW_ENGAGEMENT)
    if engagement.is_finalised:
        # A signed file is read as it was signed; nothing is written back.
        return _compile(session, engagement, persist=False)

    with locking.held(session, engagement_id, operation="compile", holder=principal.email):
        compiled = _compile(session, engagement)
        session.commit()
    return compiled


def _compile(
    session: Session, engagement: Engagement, *, persist: bool = True
) -> CompiledEngagement:
    taxonomy = load_taxonomy(engagement.standard)
    unadjusted = trial_balance_of(engagement, classified=True, taxonomy=taxonomy)

    stored = schedules_of(engagement)
    period_start = date.fromisoformat(engagement.period_start)
    period_end = date.fromisoformat(engagement.period_end)

    assets = [_fixed_asset(row) for row in stored.get("fixed_assets", [])]
    rules = _rules(stored, assets, period_start, period_end)

    with timed("compile", log, engagement_id=engagement.id):
        run = adj.run(unadjusted, rules, taxonomy, posting_date=engagement.period_end)
        if persist:
            _store_entries(session, engagement, run)

        schedule = depreciate(assets, period_start, period_end) if assets else None
        pack = compile_pack(
            run.adjusted,
            taxonomy,
            entity_name=engagement.client_name,
            period_end=engagement.period_end,
        )
        pack = attach_notes(
            pack,
            run.adjusted,
            taxonomy,
            entity=_profile(engagement, stored),
            depreciation=schedule,
        )

    if persist and engagement.stage is not Stage.FINALISED:
        engagement.stage = Stage.COMPILED if pack.is_issuable else Stage.ADJUSTED

    return CompiledEngagement(
        engagement=engagement,
        unadjusted=unadjusted,
        adjustment_run=run,
        pack=pack,
        depreciation=schedule,
    )


def _rules(stored: dict, assets, period_start: date, period_end: date) -> list:
    rules = []
    if assets:
        rules.append(adj.DepreciationCharge(assets, period_start, period_end))
    if stored.get("prepayments"):
        rules.append(
            adj.PrepaymentRelease(
                [_prepayment(row) for row in stored["prepayments"]], period_start, period_end
            )
        )
    if stored.get("accruals"):
        rules.append(adj.AccrualCharge([_accrual(row) for row in stored["accruals"]]))
    if stored.get("debtors"):
        rules.append(
            adj.DoubtfulDebtProvision([_debtor(row) for row in stored["debtors"]], period_end)
        )
    # These two always run: the participation fund and the tax charge apply
    # whether or not the client supplied any schedules.
    rules.append(adj.WorkersProfitParticipation())
    rules.append(adj.TaxProvision())
    return rules


def _store_entries(session: Session, engagement: Engagement, run: adj.AdjustmentRun) -> None:
    for existing in list(engagement.entries):
        session.delete(existing)
    session.flush()

    for entry in run.entries:
        session.add(
            JournalEntry(
                engagement_id=engagement.id,
                ref=entry.ref,
                entry_date=entry.date,
                narration=entry.narration,
                workings=entry.workings,
                source_module=entry.source_module,
                lines=[
                    {
                        "account": line.account_code,
                        "name": line.narration,
                        "side": line.side.value,
                        "amount": str(line.amount),
                    }
                    for line in entry.lines
                ],
            )
        )
    session.flush()


# --- Views ------------------------------------------------------------------


def trial_balance_of(
    engagement: Engagement, *, classified: bool = False, taxonomy=None
) -> TrialBalance:
    taxonomy = taxonomy or (load_taxonomy(engagement.standard) if classified else None)
    trial_balance = TrialBalance(period_label=engagement.period_label)

    for account in sorted(engagement.accounts, key=lambda a: a.code):
        line = taxonomy.get(account.line_code) if (taxonomy and account.line_code) else None
        trial_balance.lines.append(
            TrialBalanceLine(
                account=LedgerAccount(
                    code=account.code,
                    name=account.name,
                    element=line.element if line else None,
                    line_code=account.line_code if line else None,
                    confidence=account.confidence,
                    classified_by=account.classified_by,
                ),
                balance=account.balance,
                is_subtotal=account.is_subtotal,
                source=(
                    SourceRef(account.document_id, account.page, tuple(account.bbox))
                    if account.bbox and account.document_id and account.page
                    else None
                ),
            )
        )
    return trial_balance


def analytics_for(session: Session, principal: Principal, engagement_id: str):
    compiled = compile_engagement(session, principal, engagement_id)
    return ratio_review(compiled.pack)


def export_workbook(session: Session, principal: Principal, engagement_id: str) -> Path:
    _authorise(session, principal, engagement_id, Action.EXPORT_PACK)
    compiled = compile_engagement(session, principal, engagement_id)

    with timed("export", log, engagement_id=engagement_id):
        workbook = build_workbook(
            compiled.pack,
            compiled.unadjusted,
            compiled.adjustment_run,
            load_taxonomy(compiled.engagement.standard),
        )

    engagement = compiled.engagement
    name = f"{_slug(engagement.client_name)}-{_slug(engagement.period_label)}.xlsx"
    path = within(settings().exports_dir, name)
    workbook.save(path)

    record(session, engagement_id, "pack.exported", name, principal=principal)
    session.commit()
    return path


def counts(session: Session, engagement_id: str) -> dict[str, int]:
    """Cheap summary for a list view, without loading every row."""

    def total(model, column) -> int:
        return session.scalar(
            select(func.count()).select_from(model).where(column == engagement_id)
        ) or 0

    return {
        "accounts": total(Account, Account.engagement_id),
        "documents": total(Document, Document.engagement_id),
        "entries": total(JournalEntry, JournalEntry.engagement_id),
    }


# --- Deserialising stored schedule payloads ---------------------------------
#
# These double as validation. Every rule below corresponds to a real way a
# hand-keyed register goes wrong, and catching it here means the failure names
# the row rather than surfacing as an impossible depreciation charge later.


def _fixed_asset(row: dict) -> adj.FixedAsset:
    cost = money(str(row["cost"]))
    if cost < 0:
        raise ValueError("an asset cannot have a negative cost")

    rate = Decimal(str(row["rate"]))
    if not 0 <= rate <= 100:
        raise ValueError(f"a depreciation rate of {rate}% is not credible")

    acquired = date.fromisoformat(str(row["acquired"]))
    disposed = date.fromisoformat(str(row["disposed"])) if row.get("disposed") else None
    if disposed and disposed < acquired:
        raise ValueError("an asset cannot be disposed of before it was acquired")

    accumulated = money(str(row.get("accumulated_depreciation", "0")))
    if accumulated > cost:
        raise ValueError("accumulated depreciation cannot exceed cost")

    residual = money(str(row.get("residual_value", "0")))
    if residual > cost:
        raise ValueError("residual value cannot exceed cost")

    return adj.FixedAsset(
        ref=str(row["ref"])[:40],
        description=str(row["description"])[:200],
        category=str(row.get("category", "Other"))[:100],
        cost=cost,
        acquired=acquired,
        method=adj.DepreciationMethod(row.get("method", "straight_line")),
        rate=rate,
        accumulated_depreciation=accumulated,
        residual_value=residual,
        disposed=disposed,
        disposal_proceeds=money(str(row.get("disposal_proceeds", "0"))),
    )


def _prepayment(row: dict) -> adj.PrepaidContract:
    covers_from = date.fromisoformat(str(row["covers_from"]))
    covers_to = date.fromisoformat(str(row["covers_to"]))
    if covers_to <= covers_from:
        raise ValueError("a prepayment must cover a period that ends after it starts")

    amount = money(str(row["amount"]))
    if amount < 0:
        raise ValueError("a prepayment cannot be negative")

    return adj.PrepaidContract(
        ref=str(row["ref"])[:40],
        description=str(row["description"])[:200],
        amount=amount,
        covers_from=covers_from,
        covers_to=covers_to,
        expense_line=str(row.get("expense_line", "PL.ADMIN")),
    )


def _accrual(row: dict) -> adj.Accrual:
    amount = money(str(row["amount"]))
    if amount < 0:
        raise ValueError("an accrual cannot be negative")
    return adj.Accrual(
        ref=str(row["ref"])[:40],
        description=str(row["description"])[:200],
        amount=amount,
        expense_line=str(row.get("expense_line", "PL.ADMIN")),
        basis=str(row.get("basis", ""))[:300],
    )


def _debtor(row: dict) -> adj.DebtorBalance:
    return adj.DebtorBalance(
        customer=str(row["customer"])[:200],
        amount=money(str(row["amount"])),
        due_date=date.fromisoformat(str(row["due_date"])),
    )


def _profile(engagement: Engagement, stored: dict) -> EntityProfile:
    entity = (stored.get("entity") or [{}])[0]
    if not isinstance(entity, dict):
        entity = {}
    return EntityProfile(
        name=engagement.client_name,
        incorporation=str(entity.get("incorporation", ""))[:100],
        registered_office=str(entity.get("registered_office", ""))[:300],
        principal_activity=str(entity.get("principal_activity", ""))[:300],
    )


def _slug(text: str) -> str:
    cleaned = "".join(ch if ch.isalnum() else "-" for ch in text).strip("-").lower()
    while "--" in cleaned:
        cleaned = cleaned.replace("--", "-")
    return cleaned[:60] or "engagement"
