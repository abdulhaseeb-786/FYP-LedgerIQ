"""Engine and session handling."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from ..config import settings
from . import migrations
from .models import Base


@lru_cache(maxsize=1)
def engine():
    url = settings().resolved_database_url
    sqlite = url.startswith("sqlite")
    created = create_engine(
        url,
        # A desktop app opens the database from the request thread and from the
        # background worker, which SQLite objects to by default.
        connect_args=(
            {"check_same_thread": False, "timeout": 10} if sqlite else {}
        ),
        # No connection pool on SQLite. A pooled connection can be handed back
        # out still holding the read snapshot it took before an earlier write
        # committed, and the request then cannot see a row that demonstrably
        # exists -- which shows up as an intermittent 404 immediately after a
        # create. Opening a connection per request costs microseconds on a
        # local file and removes the failure mode entirely.
        poolclass=NullPool if sqlite else None,
        future=True,
    )
    if url.startswith("sqlite"):

        @event.listens_for(created, "connect")
        def _pragmas(connection, _record):  # noqa: ANN001
            cursor = connection.cursor()
            # Write-ahead logging so a long export does not block the UI, and
            # foreign keys, which SQLite otherwise ignores entirely.
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            # Wait for a concurrent writer rather than failing the request.
            cursor.execute("PRAGMA busy_timeout=10000")
            cursor.close()

    # create_all only adds what is missing, so an existing database keeps its
    # data and gains any new tables. Column-level changes are the migrations'
    # job; this handles the table-level case that covers most releases.
    fresh = not _has_schema(created)
    Base.metadata.create_all(created)

    if fresh:
        # A database this build just created is by definition current.
        migrations.stamp(created)
    else:
        migrations.upgrade(created, database_path=_database_path(url))

    return created


def _has_schema(created) -> bool:
    from sqlalchemy import inspect

    return bool(inspect(created).get_table_names())


def _database_path(url: str) -> Path | None:
    if not url.startswith("sqlite:///"):
        return None
    return Path(url.removeprefix("sqlite:///"))


@lru_cache(maxsize=1)
def session_factory():
    return sessionmaker(bind=engine(), expire_on_commit=False, future=True)


@contextmanager
def session_scope() -> Iterator[Session]:
    session = session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_session() -> Iterator[Session]:
    """FastAPI dependency."""
    with session_scope() as session:
        yield session
