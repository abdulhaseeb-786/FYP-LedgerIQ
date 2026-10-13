"""Schema migrations.

A desktop product is updated by someone double-clicking an installer, with a
database that already holds a year of signed engagements. There is no DBA and
no maintenance window. So the rules here are stricter than a server
application's would be:

* **The database is backed up before any migration runs.** Not as a
  convenience -- as the recovery path. A migration that fails halfway leaves a
  schema nobody can reason about, and the answer has to be "restore this file",
  not "call support".
* **A database from a newer version is refused, not downgraded.** Two versions
  of the application on one machine is a real situation (an old shortcut, a
  stale installer). The older one must not touch a schema it does not
  understand.
* **Migrations are additive wherever possible.** Adding a nullable column is
  safe on SQLite and reversible by ignoring it. Dropping or rewriting a column
  is not, and each one that does is called out where it is defined.

Version numbers are stored in SQLite's own ``user_version`` pragma rather than
a table, so there is no bootstrapping problem: an empty file reports zero.
"""

from __future__ import annotations

import logging
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import Connection, text
from sqlalchemy.engine import Engine

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Migration:
    version: int
    description: str
    apply: Callable[[Connection], None]
    # True where the step cannot be undone by ignoring it: a dropped column, a
    # rewritten value. Used to decide whether the backup is mandatory.
    destructive: bool = False


def _add_column(table: str, column: str, definition: str) -> Callable[[Connection], None]:
    """Add a column, tolerating its already being there.

    An interrupted migration can leave a column added but the version not
    bumped, and the retry must not fail on it.
    """

    def apply(connection: Connection) -> None:
        existing = {
            row[1] for row in connection.exec_driver_sql(f"PRAGMA table_info({table})").fetchall()
        }
        if column not in existing:
            connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    return apply


def _noop(connection: Connection) -> None:
    """Baseline. Everything before version 1 was pre-release."""


# Ordered, gapless, and append-only. A released version number is never reused
# and never edited: an installation that has already applied it will not run it
# again, so a change here silently applies to new installations only.
MIGRATIONS: tuple[Migration, ...] = (
    Migration(1, "baseline schema", _noop),
)

TARGET = max((m.version for m in MIGRATIONS), default=0)


class SchemaTooNew(RuntimeError):
    """The database was written by a newer version of the application."""


def current_version(engine: Engine) -> int:
    with engine.connect() as connection:
        return int(connection.exec_driver_sql("PRAGMA user_version").scalar() or 0)


def pending(engine: Engine) -> list[Migration]:
    version = current_version(engine)
    return [m for m in MIGRATIONS if m.version > version]


def upgrade(engine: Engine, *, database_path: Path | None = None) -> list[Migration]:
    """Bring the database up to the version this build expects.

    Returns the migrations that ran. Safe to call on every start-up: with
    nothing pending it does no work and touches nothing.
    """
    version = current_version(engine)

    if version > TARGET:
        raise SchemaTooNew(
            f"this database is at schema version {version} but this build only "
            f"understands {TARGET}. Install the newer version of LedgerIQ, "
            "or restore a backup taken before the upgrade."
        )

    outstanding = [m for m in MIGRATIONS if m.version > version]
    if not outstanding:
        return []

    # A brand new database has nothing to lose and no file to copy.
    if version > 0 and database_path and database_path.exists():
        backup = _backup(database_path, version)
        log.warning(
            "migrating schema; a copy of the previous database was kept",
            extra={"from": version, "to": TARGET, "backup": str(backup)},
        )

    applied = []
    for migration in outstanding:
        # Each migration is its own transaction. A failure leaves the versions
        # before it applied and recorded, so a retry resumes rather than
        # starting again against a half-changed schema.
        with engine.begin() as connection:
            migration.apply(connection)
            connection.exec_driver_sql(f"PRAGMA user_version = {migration.version}")
        applied.append(migration)
        log.info(
            "applied migration",
            extra={"version": migration.version, "description": migration.description},
        )

    return applied


def _backup(database_path: Path, version: int) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    backup = database_path.with_name(f"{database_path.name}.v{version}-{stamp}.bak")
    shutil.copy2(database_path, backup)
    return backup


def stamp(engine: Engine, version: int = TARGET) -> None:
    """Record a version without running anything.

    Used when the schema has just been created from the models, which produces
    the current shape by definition.
    """
    with engine.begin() as connection:
        connection.execute(text(f"PRAGMA user_version = {version}"))
