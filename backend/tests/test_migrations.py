"""Schema migrations.

The scenario being defended against is an accountant double-clicking an
installer over a database holding a year of signed engagements.
"""

import pytest
from sqlalchemy import create_engine, inspect, text

from ledgeriq.db import Base
from ledgeriq.db.migrations import (
    MIGRATIONS,
    TARGET,
    Migration,
    SchemaTooNew,
    _add_column,
    current_version,
    pending,
    stamp,
    upgrade,
)


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "ledgeriq.db"
    engine = create_engine(f"sqlite:///{path}", future=True)
    Base.metadata.create_all(engine)
    try:
        yield engine, path
    finally:
        engine.dispose()


def test_migration_versions_are_ordered_gapless_and_unique():
    versions = [m.version for m in MIGRATIONS]
    assert versions == sorted(versions)
    assert versions == list(range(1, len(versions) + 1))
    assert len(set(versions)) == len(versions)


def test_every_migration_says_what_it_does():
    assert all(m.description.strip() for m in MIGRATIONS)


def test_a_fresh_database_reports_version_zero_until_stamped(database):
    engine, _ = database
    assert current_version(engine) == 0
    stamp(engine)
    assert current_version(engine) == TARGET


def test_upgrading_from_zero_applies_everything(database):
    engine, path = database
    applied = upgrade(engine, database_path=path)
    assert [m.version for m in applied] == [m.version for m in MIGRATIONS]
    assert current_version(engine) == TARGET


def test_upgrading_twice_does_nothing_the_second_time(database):
    engine, path = database
    upgrade(engine, database_path=path)
    assert upgrade(engine, database_path=path) == []
    assert pending(engine) == []


def test_a_newer_database_is_refused_rather_than_downgraded(database):
    engine, path = database
    with engine.begin() as connection:
        connection.execute(text(f"PRAGMA user_version = {TARGET + 5}"))

    with pytest.raises(SchemaTooNew, match="newer|only understands|Install the newer"):
        upgrade(engine, database_path=path)


def test_a_backup_is_taken_before_an_existing_database_is_changed(database, tmp_path, monkeypatch):
    engine, path = database
    stamp(engine, 1)

    extra = Migration(2, "add a column", _add_column("engagements", "trial_column", "TEXT"))
    monkeypatch.setattr("ledgeriq.db.migrations.MIGRATIONS", (MIGRATIONS[0], extra))
    monkeypatch.setattr("ledgeriq.db.migrations.TARGET", 2)

    upgrade(engine, database_path=path)

    backups = list(tmp_path.glob("ledgeriq.db.v1-*.bak"))
    assert len(backups) == 1
    assert backups[0].stat().st_size > 0


def test_adding_a_column_that_already_exists_is_harmless(database):
    engine, _ = database
    add = _add_column("engagements", "extra_note", "TEXT")

    with engine.begin() as connection:
        add(connection)
    with engine.begin() as connection:
        add(connection)  # a retry after an interrupted migration

    assert "extra_note" in {c["name"] for c in inspect(engine).get_columns("engagements")}


def test_a_failing_migration_leaves_the_earlier_ones_recorded(database, tmp_path, monkeypatch):
    engine, path = database
    stamp(engine, 1)

    def explode(connection):
        raise RuntimeError("disk full")

    good = Migration(2, "a step that works", _add_column("engagements", "step_two", "TEXT"))
    bad = Migration(3, "a step that fails", explode)
    monkeypatch.setattr("ledgeriq.db.migrations.MIGRATIONS", (MIGRATIONS[0], good, bad))
    monkeypatch.setattr("ledgeriq.db.migrations.TARGET", 3)

    with pytest.raises(RuntimeError, match="disk full"):
        upgrade(engine, database_path=path)

    # The successful step is recorded, so a retry resumes rather than repeating.
    assert current_version(engine) == 2
    assert "step_two" in {c["name"] for c in inspect(engine).get_columns("engagements")}


def test_no_backup_is_taken_for_a_brand_new_database(database, tmp_path):
    engine, path = database
    upgrade(engine, database_path=path)
    assert list(tmp_path.glob("*.bak")) == []


def test_existing_data_survives_a_migration(database, tmp_path, monkeypatch):
    engine, path = database
    stamp(engine, 1)

    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO engagements "
                "(id, client_name, period_label, period_start, period_end, standard, stage, "
                " created_at, created_by, finalised_by) "
                "VALUES ('e1', 'Alpha Limited', 'FY2025', '2024-07-01', '2025-06-30', "
                "'fifth_schedule', 'CREATED', '2025-01-01 00:00:00', '', '')"
            )
        )

    extra = Migration(2, "add a column", _add_column("engagements", "later_column", "TEXT"))
    monkeypatch.setattr("ledgeriq.db.migrations.MIGRATIONS", (MIGRATIONS[0], extra))
    monkeypatch.setattr("ledgeriq.db.migrations.TARGET", 2)
    upgrade(engine, database_path=path)

    with engine.connect() as connection:
        name = connection.execute(
            text("SELECT client_name FROM engagements WHERE id = 'e1'")
        ).scalar()
    assert name == "Alpha Limited"
