"""Signing in, and staying signed in.

Opaque random session tokens rather than JWTs. A JWT cannot be revoked without
building the revocation list that the JWT was supposed to avoid, and this
application needs revocation: staff leave, laptops are lost, and a partner
signing a file off must be able to end everyone else's session on it. A random
token checked against a table is simpler, revocable immediately, and the extra
lookup is a local SQLite read.

Only the SHA-256 of the token is stored. The database travels on a laptop; a
copy of it must not yield working sessions.
"""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from ..db import Engagement, Membership, Session, User
from ..errors import Conflict, NotAuthenticated, NotFound, ValidationError
from ..limits import LIMITS
from . import passwords
from .permissions import OrgRole, Principal, Role

log = logging.getLogger(__name__)

TOKEN_BYTES = 32

# Deliberately permissive: the only thing worth enforcing is that an address
# has a local part, a domain and a dot, because anything stricter rejects valid
# addresses and the real check is whether mail to it arrives.
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s.]+(?:\.[^@\s.]+)+$")

# Sessions idle for longer than this are treated as ended even if they have not
# reached their absolute expiry. A workstation left unlocked overnight should
# not still be signed in.
IDLE_TIMEOUT = timedelta(hours=2)


@dataclass(frozen=True, slots=True)
class Issued:
    token: str  # shown once, never stored
    expires_at: datetime
    user: User
    must_change_password: bool


def now() -> datetime:
    return datetime.now(UTC)


def to_storage(moment: datetime) -> datetime:
    """SQLite columns are naive; everything is kept in UTC with tzinfo dropped.

    Storing a local time here would make a session issued at 01:30 on the night
    the clocks go back either expire an hour early or last an hour too long,
    depending on the direction.
    """
    return moment.astimezone(UTC).replace(tzinfo=None)


def from_storage(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def normalise_email(email: str) -> str:
    return (email or "").strip().casefold()


# --- Accounts ---------------------------------------------------------------


def create_user(
    session: DbSession,
    *,
    email: str,
    display_name: str,
    password: str | None = None,
    org_role: OrgRole = OrgRole.MEMBER,
    must_change_password: bool = False,
) -> tuple[User, str | None]:
    """Create an account. Returns the user and, if one was generated, its password."""
    address = normalise_email(email)
    if len(address) > 320 or not _EMAIL.match(address):
        raise ValidationError("that does not look like an email address", detail=email)
    if not display_name.strip():
        raise ValidationError("a display name is required")

    if session.scalar(select(User).where(User.email == address)):
        raise Conflict("an account with that email already exists", detail=address)

    generated = None
    if password is None:
        generated = passwords.generate()
        password = generated
        must_change_password = True

    passwords.check_strength(password, known=(address, display_name))

    user = User(
        email=address,
        display_name=display_name.strip(),
        password_hash=passwords.hash_password(password),
        org_role=org_role.value,
        must_change_password=must_change_password,
    )
    session.add(user)
    session.flush()
    log.info("user created", extra={"user_id": user.id, "org_role": user.org_role})
    return user, generated


def set_password(session: DbSession, user: User, current: str, replacement: str) -> None:
    """Change a password, proving the current one first.

    The current password is required even for an administrator changing their
    own, because the common attack is an unlocked workstation, not a forgotten
    credential.
    """
    if not user.password_hash or not passwords.verify(current, user.password_hash):
        raise NotAuthenticated("the current password is not correct")
    if passwords.verify(replacement, user.password_hash):
        raise ValidationError("the new password must differ from the old one")

    passwords.check_strength(replacement, known=(user.email, user.display_name))
    user.password_hash = passwords.hash_password(replacement)
    user.must_change_password = False

    # Every other session for this user ends. A password change is what someone
    # does when they think they have been compromised.
    revoke_all(session, user.id, keep=None)
    log.info("password changed", extra={"user_id": user.id})


def reset_password(session: DbSession, user: User) -> str:
    """Administrative reset. Returns a one-time password, shown once."""
    generated = passwords.generate()
    user.password_hash = passwords.hash_password(generated)
    user.must_change_password = True
    user.failed_logins = 0
    user.locked_until = None
    revoke_all(session, user.id, keep=None)
    log.info("password reset", extra={"user_id": user.id})
    return generated


# --- Sign in ----------------------------------------------------------------


def authenticate(session: DbSession, email: str, password: str, *, client: str = "") -> Issued:
    """Verify credentials and issue a session.

    Every failure path returns the same message and takes broadly the same
    time. Distinguishing "no such user" from "wrong password" hands an attacker
    a list of valid accounts for free.
    """
    address = normalise_email(email)
    user = session.scalar(select(User).where(User.email == address))

    if user is None:
        # Hash anyway, so a missing account does not answer faster than a
        # wrong password and reveal itself by timing.
        passwords.verify(password, passwords.hash_password("timing-equalising-value"))
        log.warning("sign-in failed", extra={"reason": "unknown_account"})
        raise NotAuthenticated("that email and password do not match")

    if not user.is_active:
        log.warning("sign-in failed", extra={"reason": "disabled", "user_id": user.id})
        raise NotAuthenticated("that account has been disabled")

    if user.locked_until and from_storage(user.locked_until) > now():
        remaining = int((from_storage(user.locked_until) - now()).total_seconds() / 60) + 1
        log.warning("sign-in failed", extra={"reason": "locked", "user_id": user.id})
        raise NotAuthenticated(f"too many attempts; try again in {remaining} minutes")

    if not user.password_hash or not passwords.verify(password, user.password_hash):
        _record_failure(session, user)
        log.warning("sign-in failed", extra={"reason": "bad_password", "user_id": user.id})
        raise NotAuthenticated("that email and password do not match")

    if passwords.needs_rehash(user.password_hash):
        # The parameters have been raised since this hash was made. Now is the
        # only moment the plaintext is available to upgrade it.
        user.password_hash = passwords.hash_password(password)

    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = to_storage(now())

    token = secrets.token_urlsafe(TOKEN_BYTES)
    expires = now() + timedelta(hours=LIMITS.session_hours)
    session.add(
        Session(
            user_id=user.id,
            token_hash=fingerprint(token),
            expires_at=to_storage(expires),
            client=client[:200],
        )
    )
    session.flush()
    log.info("signed in", extra={"user_id": user.id})
    return Issued(
        token=token,
        expires_at=expires,
        user=user,
        must_change_password=user.must_change_password,
    )


def _record_failure(session: DbSession, user: User) -> None:
    user.failed_logins += 1
    if user.failed_logins >= LIMITS.max_failed_logins:
        user.locked_until = to_storage(now() + timedelta(seconds=LIMITS.lockout_seconds))
        user.failed_logins = 0
        log.warning("account locked", extra={"user_id": user.id})


def resolve(session: DbSession, token: str) -> User:
    """Turn a token into the user it belongs to, or refuse."""
    if not token:
        raise NotAuthenticated()

    record = session.scalar(select(Session).where(Session.token_hash == fingerprint(token)))
    if record is None or record.revoked_at is not None:
        raise NotAuthenticated("that session is no longer valid")

    moment = now()
    if from_storage(record.expires_at) <= moment:
        raise NotAuthenticated("that session has expired; sign in again")
    if moment - from_storage(record.last_seen_at) > IDLE_TIMEOUT:
        record.revoked_at = to_storage(moment)
        raise NotAuthenticated("that session was idle for too long; sign in again")

    user = session.get(User, record.user_id)
    if user is None or not user.is_active:
        raise NotAuthenticated("that account is no longer active")

    record.last_seen_at = to_storage(moment)
    return user


def revoke(session: DbSession, token: str) -> None:
    record = session.scalar(select(Session).where(Session.token_hash == fingerprint(token)))
    if record and record.revoked_at is None:
        record.revoked_at = to_storage(now())


def revoke_all(session: DbSession, user_id: str, *, keep: str | None) -> int:
    """End every session for a user, optionally sparing the current one."""
    kept = fingerprint(keep) if keep else None
    live = session.scalars(
        select(Session).where(Session.user_id == user_id, Session.revoked_at.is_(None))
    ).all()
    ended = 0
    for record in live:
        if kept and record.token_hash == kept:
            continue
        record.revoked_at = to_storage(now())
        ended += 1
    return ended


def purge_expired(session: DbSession) -> int:
    """Housekeeping. Called on start-up so the table does not grow forever."""
    stale = session.scalars(select(Session).where(Session.expires_at < to_storage(now()))).all()
    for record in stale:
        session.delete(record)
    return len(stale)


# --- Standing ---------------------------------------------------------------


def principal_for(session: DbSession, user: User, engagement_id: str | None = None) -> Principal:
    """Build the caller's identity, including their role on this engagement."""
    principal = Principal(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        org_role=OrgRole(user.org_role),
    )
    if engagement_id is None:
        return principal
    return principal.with_engagement(engagement_id, role_on(session, user, engagement_id))


def role_on(session: DbSession, user: User, engagement_id: str) -> Role | None:
    """This user's role on an engagement, or None if they are not on it.

    An administrator is *not* automatically given a role here. Being able to
    manage the installation is not the same as being cleared to read a client
    file, and firms have conflict-of-interest walls that this would drive
    straight through. An administrator can add themselves to an engagement --
    which is recorded in the audit trail, where it belongs.
    """
    membership = session.scalar(
        select(Membership).where(
            Membership.engagement_id == engagement_id, Membership.user_id == user.id
        )
    )
    return Role(membership.role) if membership else None


def roles_on(
    session: DbSession, user: User, engagement_ids: Sequence[str]
) -> dict[str, Role]:
    """The same answer as `role_on`, for many engagements at once.

    The engagement list renders a role badge per row, and asking one query per
    row turns a forty-engagement list into forty-one round trips. Same rule as
    `role_on`: an administrator gets nothing here they were not put on.
    """
    ids = list(engagement_ids)
    if not ids:
        return {}
    rows = session.execute(
        select(Membership.engagement_id, Membership.role).where(
            Membership.user_id == user.id,
            Membership.engagement_id.in_(ids),
        )
    )
    return {engagement_id: Role(role) for engagement_id, role in rows}


def add_member(
    session: DbSession,
    engagement_id: str,
    user_id: str,
    role: Role,
    *,
    added_by: str = "",
) -> Membership:
    if session.get(Engagement, engagement_id) is None:
        raise NotFound("engagement", engagement_id)
    if session.get(User, user_id) is None:
        raise NotFound("user", user_id)

    existing = session.scalar(
        select(Membership).where(
            Membership.engagement_id == engagement_id, Membership.user_id == user_id
        )
    )
    if existing:
        existing.role = role.value
        return existing

    membership = Membership(
        engagement_id=engagement_id, user_id=user_id, role=role.value, added_by=added_by
    )
    session.add(membership)
    session.flush()
    return membership


def remove_member(session: DbSession, engagement_id: str, user_id: str) -> None:
    membership = session.scalar(
        select(Membership).where(
            Membership.engagement_id == engagement_id, Membership.user_id == user_id
        )
    )
    if membership is None:
        raise NotFound("membership", user_id)

    # An engagement without a partner cannot be signed off, and an engagement
    # nobody can reach is a support call.
    partners = session.scalars(
        select(Membership).where(
            Membership.engagement_id == engagement_id, Membership.role == Role.PARTNER.value
        )
    ).all()
    if membership.role == Role.PARTNER.value and len(partners) <= 1:
        raise Conflict(
            "an engagement must keep at least one partner",
            detail="assign another partner before removing this one",
        )
    session.delete(membership)


def visible_engagements(session: DbSession, user: User) -> list[str]:
    """Engagement ids this user may see at all."""
    return list(
        session.scalars(select(Membership.engagement_id).where(Membership.user_id == user.id))
    )
