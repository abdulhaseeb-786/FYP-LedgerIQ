"""Persistence.

SQLite through SQLAlchemy. The specification called for PostgreSQL, and that
was reconsidered: this is a single-user desktop application running entirely on
one machine, and the GPU budget is already the binding constraint. A server
process competing for the same 4 GB buys nothing. Everything here is ordinary
SQLAlchemy, so moving to PostgreSQL is a connection string if a firm ever wants
a shared engagement database.

The audit log is append-only by construction: it has no update path and nothing
in the application deletes from it. An audit trail that can be edited is not
one, and the output of this system is a statutory filing.
"""

from __future__ import annotations

import enum
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Money is stored at the precision it is reported at. SQLite has no native
# decimal type, so SQLAlchemy's Numeric handles the conversion and the
# application never sees a float.
Money = Numeric(18, 2)


def _now() -> datetime:
    return datetime.now(UTC)


def _id() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    pass


class User(Base):
    """A person who signs in.

    ``password_hash`` is nullable so an account can exist before its owner has
    set a password -- an administrator creates the account and issues a
    one-time invitation rather than choosing a password on someone's behalf.
    """

    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("email", name="uq_users_email"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    email: Mapped[str] = mapped_column(String(320))
    display_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str | None] = mapped_column(String(400), nullable=True)
    org_role: Mapped[str] = mapped_column(String(20), default="member")
    is_active: Mapped[bool] = mapped_column(default=True)

    # Lockout state. Held on the user rather than in memory so a restart does
    # not reset an attack in progress.
    failed_logins: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    must_change_password: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    memberships: Mapped[list[Membership]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Session(Base):
    """An issued sign-in token.

    Only the hash of the token is stored. A stolen database therefore yields no
    usable sessions, which matters because this database sits on a laptop that
    goes home in a bag.
    """

    __tablename__ = "sessions"
    __table_args__ = (Index("ix_sessions_user", "user_id"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    client: Mapped[str] = mapped_column(String(200), default="")


class Membership(Base):
    """One person's standing on one engagement."""

    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("engagement_id", "user_id", name="uq_membership"),
        Index("ix_membership_user", "user_id"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    engagement_id: Mapped[str] = mapped_column(ForeignKey("engagements.id"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    role: Mapped[str] = mapped_column(String(20), default="preparer")
    added_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    added_by: Mapped[str] = mapped_column(String(32), default="")

    user: Mapped[User] = relationship(back_populates="memberships")
    engagement: Mapped[Engagement] = relationship(back_populates="memberships")


class Stage(enum.StrEnum):
    CREATED = "created"
    INGESTED = "ingested"
    CLASSIFIED = "classified"
    ADJUSTED = "adjusted"
    COMPILED = "compiled"
    FINALISED = "finalised"


class Engagement(Base):
    __tablename__ = "engagements"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    client_name: Mapped[str] = mapped_column(String(200))
    period_label: Mapped[str] = mapped_column(String(60))
    period_start: Mapped[str] = mapped_column(String(10))
    period_end: Mapped[str] = mapped_column(String(10))
    standard: Mapped[str] = mapped_column(String(60), default="fifth_schedule")
    stage: Mapped[Stage] = mapped_column(Enum(Stage), default=Stage.CREATED)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    created_by: Mapped[str] = mapped_column(String(32), default="")

    # Set when a partner signs the file off. Everything that changes a figure
    # is refused while this is set.
    finalised_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finalised_by: Mapped[str] = mapped_column(String(32), default="")

    @property
    def is_finalised(self) -> bool:
        return self.finalised_at is not None

    documents: Mapped[list[Document]] = relationship(
        back_populates="engagement", cascade="all, delete-orphan"
    )
    accounts: Mapped[list[Account]] = relationship(
        back_populates="engagement", cascade="all, delete-orphan"
    )
    entries: Mapped[list[JournalEntry]] = relationship(
        back_populates="engagement", cascade="all, delete-orphan"
    )
    schedules: Mapped[list[Schedule]] = relationship(
        back_populates="engagement", cascade="all, delete-orphan"
    )
    memberships: Mapped[list[Membership]] = relationship(
        back_populates="engagement", cascade="all, delete-orphan"
    )
    datasets: Mapped[list[Dataset]] = relationship(
        back_populates="engagement", cascade="all, delete-orphan"
    )


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    engagement_id: Mapped[str] = mapped_column(ForeignKey("engagements.id"))
    filename: Mapped[str] = mapped_column(String(400))
    stored_path: Mapped[str] = mapped_column(String(600))
    kind: Mapped[str] = mapped_column(String(40), default="trial_balance")
    backend: Mapped[str] = mapped_column(String(40), default="")
    pages: Mapped[int] = mapped_column(default=0)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    engagement: Mapped[Engagement] = relationship(back_populates="documents")


class Account(Base):
    """A trial balance line, with both the read and the classified state.

    ``unadjusted_balance`` never changes after ingestion. Corrections are held
    separately in ``corrected_balance`` so that the original read is always
    recoverable -- an auditor asked to justify a figure has to be able to see
    what the document actually said.
    """

    __tablename__ = "accounts"
    __table_args__ = (Index("ix_accounts_engagement_code", "engagement_id", "code"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    engagement_id: Mapped[str] = mapped_column(ForeignKey("engagements.id"))
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(300))
    unadjusted_balance: Mapped[Decimal] = mapped_column(Money)
    corrected_balance: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    is_subtotal: Mapped[bool] = mapped_column(default=False)

    element: Mapped[str | None] = mapped_column(String(20), nullable=True)
    line_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    confidence: Mapped[float] = mapped_column(default=0.0)
    classified_by: Mapped[str] = mapped_column(String(20), default="")
    polarity_note: Mapped[str] = mapped_column(String(300), default="")

    document_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    page: Mapped[int | None] = mapped_column(nullable=True)
    bbox: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    engagement: Mapped[Engagement] = relationship(back_populates="accounts")

    @property
    def balance(self) -> Decimal:
        if self.corrected_balance is not None:
            return self.corrected_balance
        return self.unadjusted_balance


class JournalEntry(Base):
    __tablename__ = "journal_entries"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    engagement_id: Mapped[str] = mapped_column(ForeignKey("engagements.id"))
    ref: Mapped[str] = mapped_column(String(40))
    entry_date: Mapped[str] = mapped_column(String(20))
    narration: Mapped[str] = mapped_column(Text)
    workings: Mapped[str] = mapped_column(Text, default="")
    source_module: Mapped[str] = mapped_column(String(40), default="")
    lines: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    engagement: Mapped[Engagement] = relationship(back_populates="entries")


class Schedule(Base):
    """Supporting data an adjustment reads: the fixed asset register, the
    prepayment contracts, the accrual estimates, the debtor ageing.

    Held as the inputs rather than as the resulting entries, because the whole
    point of the dependency graph is that changing one input recomputes
    everything downstream of it. Storing the postings instead would freeze the
    numbers and quietly turn the graph back into a spreadsheet.
    """

    __tablename__ = "schedules"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    engagement_id: Mapped[str] = mapped_column(ForeignKey("engagements.id"))
    kind: Mapped[str] = mapped_column(String(40))  # fixed_assets, prepayments, ...
    payload: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    engagement: Mapped[Engagement] = relationship(back_populates="schedules")


class Dataset(Base):
    """A working file the later modules read: a bank statement, a payment
    register, a general ledger extract.

    Stored as parsed rows rather than as the original file, because the parse
    is where the ambiguity is resolved -- which column was the date, whether a
    figure was a debit or a credit -- and re-deriving that on every run would
    make a reconciliation depend on the version of the parser rather than on
    what the user confirmed.
    """

    __tablename__ = "datasets"
    __table_args__ = (UniqueConstraint("engagement_id", "kind", name="uq_dataset"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    engagement_id: Mapped[str] = mapped_column(ForeignKey("engagements.id"))
    kind: Mapped[str] = mapped_column(String(40))
    filename: Mapped[str] = mapped_column(String(400), default="")
    rows: Mapped[list] = mapped_column(JSON, default=list)
    mapping: Mapped[dict] = mapped_column(JSON, default=dict)
    problems: Mapped[list] = mapped_column(JSON, default=list)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    engagement: Mapped[Engagement] = relationship(back_populates="datasets")

    @property
    def row_count(self) -> int:
        return len(self.rows or [])


class EngagementLock(Base):
    """Mutual exclusion on one engagement, held in the database.

    The engagement id is the primary key, so the uniqueness constraint *is* the
    exclusion -- there is no check-then-set race to get wrong. Held here rather
    than in memory because the desktop shell, the API and a scheduled export
    can be three separate processes.
    """

    __tablename__ = "engagement_locks"

    engagement_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    holder: Mapped[str] = mapped_column(String(200))
    operation: Mapped[str] = mapped_column(String(60), default="")
    acquired_at: Mapped[datetime] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class AuditEvent(Base):
    """Append only. Nothing in the application updates or deletes a row here."""

    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_engagement_at", "engagement_id", "at"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_id)
    engagement_id: Mapped[str] = mapped_column(String(32))
    at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    action: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # Who did it. An audit trail that cannot name the actor is a log file.
    actor_id: Mapped[str] = mapped_column(String(32), default="")
    actor_name: Mapped[str] = mapped_column(String(200), default="")
    correlation_id: Mapped[str] = mapped_column(String(32), default="")
