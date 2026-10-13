"""Serialising work on one engagement.

Compiling a pack rebuilds the adjusted trial balance, deletes and rewrites the
journal, and rewrites the account rows. Two of those running at once against
the same engagement -- a reviewer refreshing the statements while a preparer
uploads a replacement trial balance -- interleave into a file that balances and
is wrong.

The lock is per engagement rather than global so two people working on two
clients never wait for each other, and it is held in the database rather than
in memory because the desktop shell, a scheduled export and the API can all be
separate processes.

Locks carry an expiry. A process killed mid-operation must not leave an
engagement permanently unusable, and the alternative -- an administrator
clearing locks by hand -- is a support call.
"""

from __future__ import annotations

import logging
import os
import socket
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .db.models import EngagementLock
from .errors import EngagementLocked

log = logging.getLogger(__name__)

# Long enough for the slowest legitimate operation (compiling and exporting a
# large pack), short enough that a crash does not block work for a coffee break.
DEFAULT_LEASE = timedelta(minutes=5)


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def whoami() -> str:
    return f"{socket.gethostname()}/{os.getpid()}"


@contextmanager
def held(
    session: Session,
    engagement_id: str,
    *,
    operation: str = "",
    holder: str = "",
    lease: timedelta = DEFAULT_LEASE,
):
    """Hold the lock for the duration of the block, or raise ``EngagementLocked``.

    The lock is committed immediately on acquisition and released in a
    ``finally``. Committing straight away is what makes it visible to another
    process; holding it inside the caller's transaction would make it invisible
    until that transaction finished, by which time it is useless.
    """
    acquire(session, engagement_id, operation=operation, holder=holder, lease=lease)
    try:
        yield
    finally:
        release(session, engagement_id)


def acquire(
    session: Session,
    engagement_id: str,
    *,
    operation: str = "",
    holder: str = "",
    lease: timedelta = DEFAULT_LEASE,
) -> None:
    holder = holder or whoami()
    now = _now()

    # Clear anything whose lease has run out before trying. A stale lock is not
    # contention, it is debris.
    expired = session.execute(
        delete(EngagementLock).where(
            EngagementLock.engagement_id == engagement_id,
            EngagementLock.expires_at < now,
        )
    )
    if expired.rowcount:
        log.warning(
            "cleared an expired lock",
            extra={"engagement_id": engagement_id, "operation": operation},
        )
        session.commit()

    existing = session.get(EngagementLock, engagement_id)
    if existing is not None:
        raise EngagementLocked(engagement_id, existing.holder)

    session.add(
        EngagementLock(
            engagement_id=engagement_id,
            holder=holder,
            operation=operation,
            acquired_at=now,
            expires_at=now + lease,
        )
    )
    try:
        session.commit()
    except IntegrityError as exc:
        # Another process inserted between the check and the commit. The
        # primary key caught it, which is the whole reason the lock is a row.
        session.rollback()
        raise EngagementLocked(engagement_id) from exc


def release(session: Session, engagement_id: str) -> None:
    try:
        session.execute(
            delete(EngagementLock).where(EngagementLock.engagement_id == engagement_id)
        )
        session.commit()
    except Exception:  # noqa: BLE001 - releasing must not mask the original error
        session.rollback()
        log.exception("could not release lock", extra={"engagement_id": engagement_id})


def current(session: Session, engagement_id: str) -> EngagementLock | None:
    """The live lock on an engagement, if any. Expired leases read as free."""
    lock = session.get(EngagementLock, engagement_id)
    if lock is None:
        return None
    return None if lock.expires_at < _now() else lock


def clear_stale(session: Session) -> int:
    """Housekeeping on start-up: nothing this process left behind is live."""
    removed = session.execute(
        delete(EngagementLock).where(EngagementLock.expires_at < _now())
    ).rowcount
    session.commit()
    return removed or 0


def all_locks(session: Session) -> list[EngagementLock]:
    return list(session.scalars(select(EngagementLock)))
