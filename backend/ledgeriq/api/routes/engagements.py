"""Engagements: the file itself, who is on it, and signing it off."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import Field
from sqlalchemy.orm import Session

from ... import service
from ...auth import service as auth
from ...auth.permissions import Action, Principal, Role
from ...db import User, get_session
from ...errors import LimitExceeded, NotFound, ValidationError
from ...limits import LIMITS
from .. import mapping
from ..deps import current_user, for_engagement
from ..schemas import (
    AccountOut,
    AuditEventOut,
    ClassifyOut,
    CorrectionIn,
    EngagementIn,
    EngagementOut,
    IngestOut,
    Model,
    PackOut,
    RatioOut,
    ScheduleIn,
    TrialBalanceOut,
)

router = APIRouter(prefix="/engagements", tags=["engagements"])

# Read in chunks so a large upload never sits in memory in full. The limit is
# enforced as the bytes arrive rather than from the Content-Length header,
# which a client controls and can lie about.
CHUNK = 1024 * 1024


class MemberIn(Model):
    user_id: str
    role: str


class MemberOut(Model):
    user_id: str
    email: str
    display_name: str
    role: str


class ReopenIn(Model):
    reason: str = Field(min_length=1, max_length=500)


class ReclassifyIn(Model):
    code: str = Field(max_length=40)
    line_code: str = Field(max_length=60)


def _principal(session: Session, user: User, engagement_id: str) -> Principal:
    return for_engagement(session, user, engagement_id)


def _role(principal: Principal) -> str | None:
    """The caller's role, as the wire wants it.

    Every engagement response carries this. The interface uses it to decide
    which controls to offer, so when it is missing the whole write side of the
    product greys itself out for the very person who owns the file -- while the
    server would have allowed the request. It is a courtesy, never the control:
    the server checks each request regardless.
    """
    role = principal.engagement_role
    return role.value if role else None


# --- The engagement ---------------------------------------------------------


@router.post("", response_model=EngagementOut, status_code=201)
def create(
    body: EngagementIn,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    principal = auth.principal_for(session, user)
    engagement = service.create_engagement(
        session,
        principal,
        client_name=body.client_name,
        period_label=body.period_label,
        period_start=body.period_start,
        period_end=body.period_end,
        standard=body.standard,
    )
    return mapping.engagement(
        engagement,
        service.counts(session, engagement.id),
        role=_role(auth.principal_for(session, user, engagement.id)),
    )


@router.get("", response_model=list[EngagementOut])
def index(session: Session = Depends(get_session), user: User = Depends(current_user)):
    principal = auth.principal_for(session, user)
    rows = service.list_engagements(session, principal)
    # One query for every role rather than one per row.
    roles = auth.roles_on(session, user, [row.id for row in rows])
    return [
        mapping.engagement(
            row,
            service.counts(session, row.id),
            role=roles[row.id].value if row.id in roles else None,
        )
        for row in rows
    ]


@router.get("/{engagement_id}", response_model=EngagementOut)
def read(
    engagement_id: str,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    principal = _principal(session, user, engagement_id)
    engagement = service.get(session, principal, engagement_id)
    return mapping.engagement(
        engagement, service.counts(session, engagement_id), role=_role(principal)
    )


@router.delete("/{engagement_id}", status_code=204)
def remove(
    engagement_id: str,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    service.delete_engagement(session, _principal(session, user, engagement_id), engagement_id)


@router.post("/{engagement_id}/finalise", response_model=EngagementOut)
def finalise(
    engagement_id: str,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    principal = _principal(session, user, engagement_id)
    engagement = service.finalise(session, principal, engagement_id)
    return mapping.engagement(
        engagement, service.counts(session, engagement_id), role=_role(principal)
    )


@router.post("/{engagement_id}/reopen", response_model=EngagementOut)
def reopen(
    engagement_id: str,
    body: ReopenIn,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    principal = _principal(session, user, engagement_id)
    engagement = service.reopen(session, principal, engagement_id, body.reason)
    return mapping.engagement(
        engagement, service.counts(session, engagement_id), role=_role(principal)
    )


# --- The team ---------------------------------------------------------------


@router.get("/{engagement_id}/team", response_model=list[MemberOut])
def team(
    engagement_id: str,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    principal = _principal(session, user, engagement_id)
    engagement = service.get(session, principal, engagement_id)
    return [
        MemberOut(
            user_id=m.user.id,
            email=m.user.email,
            display_name=m.user.display_name,
            role=m.role,
        )
        for m in engagement.memberships
    ]


@router.put("/{engagement_id}/team", response_model=list[MemberOut])
def set_member(
    engagement_id: str,
    body: MemberIn,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    principal = _principal(session, user, engagement_id)
    service.get(session, principal, engagement_id)
    principal.require(Action.MANAGE_ENGAGEMENT_TEAM)

    try:
        role = Role(body.role)
    except ValueError as exc:
        raise ValidationError(f"unknown role {body.role!r}") from exc

    # A reviewer may staff an engagement but must not promote someone above
    # their own standing, which would be a route to granting themselves
    # sign-off by proxy.
    if role.rank > principal.engagement_role.rank:
        from ...errors import NotPermitted

        raise NotPermitted(f"assign the {role.value} role", required=role.value)

    auth.add_member(session, engagement_id, body.user_id, role, added_by=principal.user_id)
    service.record(
        session,
        engagement_id,
        "team.changed",
        f"{body.user_id} set to {role.value}",
        principal=principal,
    )
    session.commit()
    return team(engagement_id, session, user)


@router.delete("/{engagement_id}/team/{user_id}", status_code=204)
def remove_member(
    engagement_id: str,
    user_id: str,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    principal = _principal(session, user, engagement_id)
    service.get(session, principal, engagement_id)
    principal.require(Action.MANAGE_ENGAGEMENT_TEAM)

    auth.remove_member(session, engagement_id, user_id)
    service.record(
        session, engagement_id, "team.changed", f"{user_id} removed", principal=principal
    )
    session.commit()


# --- Documents and figures --------------------------------------------------


@router.post("/{engagement_id}/documents", response_model=IngestOut)
async def upload(
    engagement_id: str,
    request: Request,
    file: UploadFile = File(...),
    # Which worksheet to read, when the workbook holds more than one trial
    # balance. Omitted on the first upload -- the reader chooses and reports
    # the alternatives -- then supplied when the user picks a different one.
    sheet: str = Form(""),
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    principal = _principal(session, user, engagement_id)
    original = file.filename or "upload"
    suffix = Path(original).suffix[:16]

    # Streamed to a temporary file: the backends read from disk, and a scanned
    # ledger is not something to hold in memory on a machine with 8 GB.
    #
    # mkstemp hands back an open descriptor as well as a name. On Windows the
    # file cannot be deleted while that descriptor is open, so leaving it would
    # leak a temporary file on every single upload.
    handle_fd, staged_name = tempfile.mkstemp(suffix=suffix)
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

        document, result = service.add_document(
            session, principal, engagement_id, staged, original, sheet=sheet or None
        )
    finally:
        staged.unlink(missing_ok=True)

    return mapping.ingest_result(document, result)


@router.get("/{engagement_id}/trial-balance", response_model=TrialBalanceOut)
def trial_balance(
    engagement_id: str,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    engagement = service.get(session, _principal(session, user, engagement_id), engagement_id)
    return mapping.trial_balance(engagement)


@router.post("/{engagement_id}/corrections", response_model=AccountOut)
def correct(
    engagement_id: str,
    body: CorrectionIn,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    account = service.correct_balance(
        session,
        _principal(session, user, engagement_id),
        engagement_id,
        body.code,
        body.value,
        body.reason,
    )
    return mapping.account(account)


@router.delete("/{engagement_id}/corrections/{code}", response_model=AccountOut)
def revert(
    engagement_id: str,
    code: str,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    account = service.revert_correction(
        session, _principal(session, user, engagement_id), engagement_id, code
    )
    return mapping.account(account)


# --- Classification, schedules, statements ----------------------------------


@router.post("/{engagement_id}/classify", response_model=ClassifyOut)
def classify(
    engagement_id: str,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    result = service.classify(session, _principal(session, user, engagement_id), engagement_id)
    return mapping.classification(result)


@router.post("/{engagement_id}/reclassify", response_model=AccountOut)
def reclassify(
    engagement_id: str,
    body: ReclassifyIn,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    account = service.reclassify_account(
        session,
        _principal(session, user, engagement_id),
        engagement_id,
        body.code,
        body.line_code,
    )
    return mapping.account(account)


@router.put("/{engagement_id}/schedules", status_code=204)
def set_schedule(
    engagement_id: str,
    body: ScheduleIn,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    service.set_schedule(
        session, _principal(session, user, engagement_id), engagement_id, body.kind, body.rows
    )


@router.get("/{engagement_id}/schedules/{kind}")
def get_schedule(
    engagement_id: str,
    kind: str,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    engagement = service.get(session, _principal(session, user, engagement_id), engagement_id)
    if kind not in service.SCHEDULE_KINDS:
        raise NotFound("schedule", kind)
    return {"kind": kind, "rows": service.schedules_of(engagement).get(kind, [])}


@router.get("/{engagement_id}/pack", response_model=PackOut)
def pack(
    engagement_id: str,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    compiled = service.compile_engagement(
        session, _principal(session, user, engagement_id), engagement_id
    )
    return mapping.pack(compiled)


@router.get("/{engagement_id}/analytics", response_model=list[RatioOut])
def analytics(
    engagement_id: str,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    review = service.analytics_for(session, _principal(session, user, engagement_id), engagement_id)
    return mapping.ratios(review)


@router.get("/{engagement_id}/history", response_model=list[AuditEventOut])
def history(
    engagement_id: str,
    limit: int = Query(default=LIMITS.default_page_size, ge=1, le=LIMITS.max_page_size),
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    events = service.history(
        session, _principal(session, user, engagement_id), engagement_id, limit=limit
    )
    return [mapping.audit_event(event) for event in events]


@router.get("/{engagement_id}/export")
def export(
    engagement_id: str,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    path = service.export_workbook(
        session, _principal(session, user, engagement_id), engagement_id
    )
    return FileResponse(
        path,
        filename=path.name,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
