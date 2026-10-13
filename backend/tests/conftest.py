"""Shared fixtures.

One realistic client runs through most of the suite: a small manufacturer with
fixed assets on two depreciation bases, an accrual, and enough profit to pull
the participation fund and tax charge into play. Building it once here keeps
the module tests focused on behaviour rather than on setup.
"""

from datetime import date
from decimal import Decimal

import pytest

from ledgeriq.adjustments import (
    Accrual,
    AccrualCharge,
    DepreciationCharge,
    DepreciationMethod,
    FixedAsset,
    TaxProvision,
    WorkersProfitParticipation,
    depreciate,
    run,
)
from ledgeriq.coa import LexicalMatcher, load, normalise
from ledgeriq.export import build
from ledgeriq.ledger import Account, TrialBalance, TrialBalanceLine
from ledgeriq.money import money
from ledgeriq.statements import EntityProfile, attach_notes, compile_pack

YEAR_START = date(2024, 7, 1)
YEAR_END = date(2025, 6, 30)
ENTITY = "Alpha Corporation (Private) Limited"

CHART = [
    ("1010", "Cash At Bank", "520000"),
    ("1050", "Trade Debtors", "840000"),
    ("1400", "Plant & Machinery", "2000000"),
    ("1410", "Motor Vehicles", "1200000"),
    ("1450", "Accum. Depreciation - Plant", "-400000"),
    ("2010", "Sundry Creditors", "-1810000"),
    ("3010", "Paid Up Capital", "-1000000"),
    ("3020", "Retained Earnings", "-370000"),
    ("4010", "Local Sales", "-4200000"),
    ("5010", "Cost Of Goods Sold", "2600000"),
    ("6010", "Salaries & Wages", "620000"),
]

ASSETS = [
    FixedAsset(
        "FA-1",
        "Plant and machinery",
        "Plant and machinery",
        money("2000000"),
        date(2022, 7, 1),
        DepreciationMethod.REDUCING_BALANCE,
        Decimal("10"),
        accumulated_depreciation=money("400000"),
    ),
    FixedAsset(
        "FA-2",
        "Delivery van",
        "Vehicles",
        money("1200000"),
        date(2025, 1, 1),
        DepreciationMethod.STRAIGHT_LINE,
        Decimal("20"),
    ),
]

# A deliberately small trial balance for the invariant tests: two sub-accounts
# under a printed subtotal, both sides of the balance sheet, and a profit and
# loss. Enough to exercise parity and roll-ups without a fixture file.
SIMPLE = [
    ("1010", "Cash at bank", "150000.00", "1299", False),
    ("1200", "Trade debtors", "84000.00", "1299", False),
    ("1299", "Total current assets", "234000.00", None, True),
    ("2100", "Trade creditors", "-61000.00", None, False),
    ("3000", "Share capital", "-100000.00", None, False),
    ("4000", "Sales", "-220000.00", None, False),
    ("5000", "Cost of sales", "147000.00", None, False),
]


def build_trial_balance(**overrides) -> TrialBalance:
    tb = TrialBalance(period_label="FY2025")
    for code, name, balance, parent, subtotal in SIMPLE:
        tb.lines.append(
            TrialBalanceLine(
                account=Account(code=code, name=name, parent_code=parent),
                balance=money(overrides.get(code, balance)),
                is_subtotal=subtotal,
            )
        )
    return tb


@pytest.fixture
def trial_balance() -> TrialBalance:
    return build_trial_balance()


# --- An isolated database per test -------------------------------------------
#
# Bound directly rather than through the application's cached engine, so a test
# that writes cannot reach another test's data and nothing has to be reset.


@pytest.fixture
def db(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from ledgeriq.db import Base

    db_engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}", future=True)
    Base.metadata.create_all(db_engine)
    session = sessionmaker(bind=db_engine, expire_on_commit=False, future=True)()
    try:
        yield session
    finally:
        session.rollback()
        session.close()
        db_engine.dispose()


@pytest.fixture
def member(db):
    from ledgeriq.auth import service as auth

    user, _ = auth.create_user(
        db,
        email="member@firm.pk",
        display_name="Ayesha Khan",
        password="correct-horse-battery-staple",
    )
    return user


@pytest.fixture
def administrator(db):
    from ledgeriq.auth import service as auth
    from ledgeriq.auth.permissions import OrgRole

    user, _ = auth.create_user(
        db,
        email="admin@firm.pk",
        display_name="Firm Administrator",
        password="correct-horse-battery-staple",
        org_role=OrgRole.ADMIN,
    )
    return user


@pytest.fixture
def engagement_row(db):
    from ledgeriq.db import Engagement

    row = Engagement(
        client_name="Alpha Corporation (Private) Limited",
        period_label="FY2025",
        period_start="2024-07-01",
        period_end="2025-06-30",
    )
    db.add(row)
    db.flush()
    return row


@pytest.fixture(scope="session")
def taxonomy():
    return load()


@pytest.fixture(scope="session")
def matcher(taxonomy):
    # Lexical only: the suite must run with no torch and no downloaded weights.
    return LexicalMatcher(taxonomy)


@pytest.fixture(scope="session")
def unadjusted(taxonomy, matcher) -> TrialBalance:
    tb = TrialBalance(period_label="FY2025")
    for code, name, balance in CHART:
        tb.lines.append(TrialBalanceLine(Account(code, name), money(balance)))
    return normalise(tb, taxonomy=taxonomy, matcher=matcher).trial_balance


@pytest.fixture(scope="session")
def adjustment_run(unadjusted, taxonomy):
    adjustments = [
        DepreciationCharge(ASSETS, YEAR_START, YEAR_END),
        AccrualCharge([Accrual("AC-1", "Audit fee", money("150000"), "PL.ADMIN", "letter")]),
        WorkersProfitParticipation(),
        TaxProvision(),
    ]
    return run(unadjusted, adjustments, taxonomy, posting_date="2025-06-30")


@pytest.fixture(scope="session")
def adjusted(adjustment_run) -> TrialBalance:
    return adjustment_run.adjusted


@pytest.fixture(scope="session")
def depreciation_schedule():
    return depreciate(ASSETS, YEAR_START, YEAR_END)


@pytest.fixture(scope="session")
def pack(adjusted, taxonomy, depreciation_schedule):
    compiled = compile_pack(adjusted, taxonomy, entity_name=ENTITY)
    return attach_notes(
        compiled,
        adjusted,
        taxonomy,
        entity=EntityProfile(
            name=ENTITY, principal_activity="manufacture of industrial fittings"
        ),
        depreciation=depreciation_schedule,
    )


@pytest.fixture(scope="session")
def pack_with_exception(adjusted, taxonomy):
    """An asset in the register that was never capitalised in the ledger."""
    orphan = [
        *ASSETS,
        FixedAsset(
            "FA-9",
            "Uncapitalised machine",
            "Plant and machinery",
            money("750000"),
            date(2024, 8, 1),
            DepreciationMethod.STRAIGHT_LINE,
            Decimal("10"),
        ),
    ]
    compiled = compile_pack(adjusted, taxonomy, entity_name=ENTITY)
    return attach_notes(
        compiled,
        adjusted,
        taxonomy,
        entity=EntityProfile(name=ENTITY),
        depreciation=depreciate(orphan, YEAR_START, YEAR_END),
    )


@pytest.fixture(scope="session")
def workbook(pack, unadjusted, adjustment_run, taxonomy):
    return build(pack, unadjusted, adjustment_run, taxonomy)
