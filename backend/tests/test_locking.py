from datetime import timedelta

import pytest

from ledgeriq import locking
from ledgeriq.errors import EngagementLocked


def test_a_lock_is_visible_to_another_session(db, engagement_row, tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    locking.acquire(db, engagement_row.id, operation="compile")

    # A genuinely separate connection, as another process would have.
    other_engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}", future=True)
    other = sessionmaker(bind=other_engine, future=True)()
    try:
        assert locking.current(other, engagement_row.id) is not None
        with pytest.raises(EngagementLocked):
            locking.acquire(other, engagement_row.id)
    finally:
        other.close()
        other_engine.dispose()


def test_the_holder_is_reported_so_a_user_knows_who_to_ask(db, engagement_row):
    locking.acquire(db, engagement_row.id, holder="ayesha@firm.pk", operation="upload")
    with pytest.raises(EngagementLocked) as caught:
        locking.acquire(db, engagement_row.id)
    assert "ayesha@firm.pk" in str(caught.value)


def test_releasing_frees_the_engagement(db, engagement_row):
    locking.acquire(db, engagement_row.id)
    locking.release(db, engagement_row.id)
    assert locking.current(db, engagement_row.id) is None
    locking.acquire(db, engagement_row.id)


def test_the_context_manager_releases_even_when_the_body_raises(db, engagement_row):
    with pytest.raises(ZeroDivisionError):
        with locking.held(db, engagement_row.id, operation="compile"):
            raise ZeroDivisionError

    assert locking.current(db, engagement_row.id) is None


def test_an_expired_lease_does_not_block_new_work(db, engagement_row):
    # A process killed mid-operation must not wedge the engagement forever.
    locking.acquire(db, engagement_row.id, lease=timedelta(seconds=-1))
    assert locking.current(db, engagement_row.id) is None
    locking.acquire(db, engagement_row.id)


def test_releasing_a_lock_that_is_not_held_is_harmless(db, engagement_row):
    locking.release(db, engagement_row.id)
    locking.release(db, engagement_row.id)


def test_locks_on_different_engagements_do_not_contend(db, engagement_row):
    from ledgeriq.db import Engagement

    other = Engagement(
        client_name="Beta Mills Limited",
        period_label="FY2025",
        period_start="2024-07-01",
        period_end="2025-06-30",
    )
    db.add(other)
    db.flush()

    locking.acquire(db, engagement_row.id)
    locking.acquire(db, other.id)  # must not raise


def test_stale_locks_are_cleared_on_start_up(db, engagement_row):
    locking.acquire(db, engagement_row.id, lease=timedelta(seconds=-1))
    assert locking.clear_stale(db) == 1
    assert locking.all_locks(db) == []


def test_a_live_lock_survives_the_stale_sweep(db, engagement_row):
    locking.acquire(db, engagement_row.id, lease=timedelta(minutes=10))
    assert locking.clear_stale(db) == 0
    assert len(locking.all_locks(db)) == 1
