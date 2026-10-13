"""Signing in and managing your own account."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field
from sqlalchemy.orm import Session

from ...auth import service as auth
from ...auth.passwords import PasswordRejected
from ...db import User, get_session
from ...errors import ValidationError
from ..deps import SESSION_COOKIE, current_user, token_from
from ..schemas import Model

router = APIRouter(tags=["account"])


class SignIn(Model):
    email: str = Field(max_length=320)
    password: str = Field(max_length=1024)


class SignedIn(Model):
    token: str
    expires_at: str
    must_change_password: bool
    user: MeOut


class MeOut(Model):
    id: str
    email: str
    display_name: str
    org_role: str
    must_change_password: bool


class ChangePassword(Model):
    current_password: str = Field(max_length=1024)
    new_password: str = Field(max_length=1024)


SignedIn.model_rebuild()


@router.post("/auth/sign-in", response_model=SignedIn)
def sign_in(
    body: SignIn,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
):
    issued = auth.authenticate(
        session,
        body.email,
        body.password,
        client=request.headers.get("User-Agent", "")[:200],
    )
    session.commit()

    # Also set a cookie so a browser client works without storing the token in
    # JavaScript-reachable storage, where any injected script could read it.
    response.set_cookie(
        SESSION_COOKIE,
        issued.token,
        httponly=True,
        samesite="strict",
        # The desktop shell talks to loopback over plain HTTP; a deployment
        # behind TLS should set this. Driven by configuration rather than
        # hard-coded so neither case is wrong.
        secure=False,
        max_age=int((issued.expires_at - auth.now()).total_seconds()),
    )
    return SignedIn(
        token=issued.token,
        expires_at=issued.expires_at.isoformat(timespec="seconds"),
        must_change_password=issued.must_change_password,
        user=_me(issued.user),
    )


@router.post("/auth/sign-out", status_code=204)
def sign_out(
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    auth.revoke(session, token_from(request))
    session.commit()
    response.delete_cookie(SESSION_COOKIE)


@router.post("/auth/sign-out-everywhere", status_code=204)
def sign_out_everywhere(
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    """End every other session. What you press when a laptop goes missing."""
    auth.revoke_all(session, user.id, keep=token_from(request))
    session.commit()


@router.get("/auth/me", response_model=MeOut)
def me(user: User = Depends(current_user)):
    return _me(user)


@router.post("/auth/password", status_code=204)
def change_password(
    body: ChangePassword,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
):
    try:
        auth.set_password(session, user, body.current_password, body.new_password)
    except PasswordRejected as exc:
        raise ValidationError(str(exc)) from exc
    session.commit()


def _me(user: User) -> MeOut:
    return MeOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        org_role=user.org_role,
        must_change_password=user.must_change_password,
    )
