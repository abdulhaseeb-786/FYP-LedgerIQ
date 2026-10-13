"""User administration.

Every route here requires the installation administrator role. Note what is
*not* here: no way for an administrator to read a client engagement. Managing
the installation and being cleared to see a client file are different things,
and firms have conflict-of-interest walls that conflating them would breach.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...auth import service as auth
from ...auth.passwords import PasswordRejected
from ...auth.permissions import Action, OrgRole, Principal
from ...db import User, get_session
from ...errors import Conflict, NotFound, ValidationError
from ..deps import current_principal
from ..schemas import Model

router = APIRouter(prefix="/admin", tags=["administration"])


class CreateUser(Model):
    email: str = Field(max_length=320)
    display_name: str = Field(max_length=200)
    org_role: str = "member"


class UserOut(Model):
    id: str
    email: str
    display_name: str
    org_role: str
    is_active: bool
    must_change_password: bool
    is_locked: bool
    last_login_at: str | None


class CreatedUser(Model):
    user: UserOut
    # Shown once. There is no route that returns it again, deliberately.
    one_time_password: str


@router.get("/users", response_model=list[UserOut])
def list_users(
    session: Session = Depends(get_session),
    principal: Principal = Depends(current_principal),
):
    principal.require(Action.MANAGE_USERS)
    return [_out(user) for user in session.scalars(select(User).order_by(User.email))]


@router.post("/users", response_model=CreatedUser, status_code=201)
def create_user(
    body: CreateUser,
    session: Session = Depends(get_session),
    principal: Principal = Depends(current_principal),
):
    principal.require(Action.MANAGE_USERS)
    try:
        role = OrgRole(body.org_role)
    except ValueError as exc:
        raise ValidationError(f"unknown role {body.org_role!r}") from exc

    user, generated = auth.create_user(
        session, email=body.email, display_name=body.display_name, org_role=role
    )
    session.commit()
    return CreatedUser(user=_out(user), one_time_password=generated or "")


@router.post("/users/{user_id}/reset-password", response_model=CreatedUser)
def reset_password(
    user_id: str,
    session: Session = Depends(get_session),
    principal: Principal = Depends(current_principal),
):
    principal.require(Action.MANAGE_USERS)
    user = _load(session, user_id)
    try:
        generated = auth.reset_password(session, user)
    except PasswordRejected as exc:  # pragma: no cover - generated passwords always pass
        raise ValidationError(str(exc)) from exc
    session.commit()
    return CreatedUser(user=_out(user), one_time_password=generated)


@router.post("/users/{user_id}/disable", response_model=UserOut)
def disable_user(
    user_id: str,
    session: Session = Depends(get_session),
    principal: Principal = Depends(current_principal),
):
    principal.require(Action.MANAGE_USERS)
    user = _load(session, user_id)

    if user.id == principal.user_id:
        raise Conflict(
            "you cannot disable your own account",
            detail="ask another administrator, so an installation is never left without one",
        )
    if user.org_role == OrgRole.ADMIN.value and _admin_count(session) <= 1:
        raise Conflict("an installation must keep at least one administrator")

    user.is_active = False
    auth.revoke_all(session, user.id, keep=None)
    session.commit()
    return _out(user)


@router.post("/users/{user_id}/enable", response_model=UserOut)
def enable_user(
    user_id: str,
    session: Session = Depends(get_session),
    principal: Principal = Depends(current_principal),
):
    principal.require(Action.MANAGE_USERS)
    user = _load(session, user_id)
    user.is_active = True
    user.failed_logins = 0
    user.locked_until = None
    session.commit()
    return _out(user)


@router.post("/users/{user_id}/role", response_model=UserOut)
def set_role(
    user_id: str,
    body: dict,
    session: Session = Depends(get_session),
    principal: Principal = Depends(current_principal),
):
    principal.require(Action.MANAGE_USERS)
    user = _load(session, user_id)

    try:
        role = OrgRole(str(body.get("org_role", "")))
    except ValueError as exc:
        raise ValidationError(f"unknown role {body.get('org_role')!r}") from exc

    if (
        user.org_role == OrgRole.ADMIN.value
        and role is not OrgRole.ADMIN
        and _admin_count(session) <= 1
    ):
        raise Conflict("an installation must keep at least one administrator")

    user.org_role = role.value
    session.commit()
    return _out(user)


def _load(session: Session, user_id: str) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise NotFound("user", user_id)
    return user


def _admin_count(session: Session) -> int:
    return len(
        list(
            session.scalars(
                select(User).where(
                    User.org_role == OrgRole.ADMIN.value, User.is_active.is_(True)
                )
            )
        )
    )


def _out(user: User) -> UserOut:
    from ...auth.service import from_storage, now

    locked = bool(user.locked_until and from_storage(user.locked_until) > now())
    return UserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        org_role=user.org_role,
        is_active=user.is_active,
        must_change_password=user.must_change_password,
        is_locked=locked,
        last_login_at=user.last_login_at.isoformat(timespec="seconds")
        if user.last_login_at
        else None,
    )
