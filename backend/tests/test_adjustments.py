from datetime import date
from decimal import Decimal

import pytest

from ledgeriq.adjustments import (
    Accrual,
    AccrualCharge,
    DebtorBalance,
    DepreciationCharge,
    DepreciationMethod,
    DoubtfulDebtProvision,
    FixedAsset,
    ManualAdjustment,
    Posting,
    PrepaidContract,
    PrepaymentRelease,
    TaxProvision,
    WorkersProfitParticipation,
    depreciate,
    run,
    topological_order,
)
from ledgeriq.coa import LexicalMatcher, load, normalise
from ledgeriq.ledger import Account, Side, TrialBalance, TrialBalanceLine
from ledgeriq.money import money

YEAR_START = date(2024, 7, 1)
YEAR_END = date(2025, 6, 30)

CHART = [
    ("1010", "Cash At Bank", "520000"),
    ("1050", "Trade Debtors", "840000"),
    ("1300", "Prepaid Insurance", "120000"),
    ("1400", "Plant & Machinery", "2000000"),
    ("1450", "Accum. Depreciation - Plant", "-400000"),
    ("2010", "Sundry Creditors", "-610000"),
    ("3010", "Paid Up Capital", "-1000000"),
    ("3020", "Retained Earnings", "-370000"),
    ("4010", "Local Sales", "-4200000"),
    ("5010", "Cost Of Goods Sold", "2600000"),
    ("6010", "Salaries & Wages", "500000"),
]


@pytest.fixture(scope="module")
def taxonomy():
    return load()


@pytest.fixture
def classified(taxonomy):
    tb = TrialBalance(period_label="FY2025")
    for code, name, balance in CHART:
        tb.lines.append(TrialBalanceLine(Account(code, name), money(balance)))
    return normalise(tb, taxonomy=taxonomy, matcher=LexicalMatcher(taxonomy)).trial_balance


@pytest.fixture
def standard_run(classified, taxonomy):
    assets = [
        FixedAsset(
            "FA-1",
            "Plant and machinery",
            "Plant and machinery",
            money("2000000"),
            date(2022, 7, 1),
            DepreciationMethod.REDUCING_BALANCE,
            Decimal("10"),
            accumulated_depreciation=money("400000"),
        )
    ]
    adjustments = [
        DepreciationCharge(assets, YEAR_START, YEAR_END),
        PrepaymentRelease(
            [
                PrepaidContract(
                    "PP-1",
                    "Annual insurance premium",
                    money("120000"),
                    date(2025, 1, 1),
                    date(2025, 12, 31),
                    "PL.ADMIN",
                )
            ],
            YEAR_START,
            YEAR_END,
        ),
        AccrualCharge(
            [Accrual("AC-1", "Audit fee", money("150000"), "PL.ADMIN", "engagement letter")]
        ),
        DoubtfulDebtProvision(
            [
                DebtorBalance("Alpha Traders", money("500000"), date(2025, 5, 1)),
                DebtorBalance("Beta Mills", money("340000"), date(2024, 3, 1)),
            ],
            YEAR_END,
        ),
        WorkersProfitParticipation(),
        TaxProvision(),
    ]
    return run(classified, adjustments, taxonomy, posting_date="2025-06-30")


def test_every_adjustment_posts_a_balanced_entry(standard_run):
    # JournalEntry refuses to construct unbalanced, so reaching here is the
    # assertion; this pins that all six actually fired.
    assert len(standard_run.entries) == 6
    assert not standard_run.skipped


def test_adjusted_trial_balance_still_balances(standard_run):
    assert standard_run.adjusted.parity_delta == 0


def test_dependent_charges_see_upstream_adjustments(standard_run):
    # WPPF is 5/105 of profit before tax; tax is charged on profit net of WPPF.
    wppf = standard_run.entry("AJE-05")
    tax = standard_run.entry("AJE-06")

    assert wppf.amount == money("18602.83")
    # 390,659.34 - 18,602.83 = 372,056.51 at 29%
    assert tax.amount == money("107896.39")


def test_dependency_order_is_respected(standard_run):
    order = standard_run.order
    assert order.index("AJE-05") > order.index("AJE-04")
    assert order.index("AJE-06") > order.index("AJE-05")


def test_a_dependency_cycle_is_reported_not_iterated():
    a = ManualAdjustment("A", "a", "a", (), depends_on=("B",))
    b = ManualAdjustment("B", "b", "b", (), depends_on=("A",))
    with pytest.raises(ValueError, match="cycle"):
        topological_order([a, b])


def test_absent_dependencies_are_ordering_hints_not_requirements():
    # A client with no fixed assets has no AJE-01, and the participation fund
    # must still run rather than blocking the whole set.
    order = topological_order([WorkersProfitParticipation(), TaxProvision()])
    assert order == ["AJE-05", "AJE-06"]


def test_reducing_balance_charges_on_written_down_value_not_cost():
    asset = FixedAsset(
        "FA-1",
        "Plant",
        "Plant",
        money("2000000"),
        date(2022, 7, 1),
        DepreciationMethod.REDUCING_BALANCE,
        Decimal("10"),
        accumulated_depreciation=money("400000"),
    )
    schedule = depreciate([asset], YEAR_START, YEAR_END)
    row = schedule.rows[0]
    assert row.charge_base == money("1600000")
    assert row.charge == money("160000")


def test_additions_are_pro_rated_by_days_held():
    asset = FixedAsset(
        "FA-2",
        "Vehicle bought mid-year",
        "Vehicles",
        money("1200000"),
        date(2025, 1, 1),  # roughly half the year
        DepreciationMethod.STRAIGHT_LINE,
        Decimal("20"),
    )
    schedule = depreciate([asset], YEAR_START, YEAR_END)
    row = schedule.rows[0]
    full_year = money("240000")
    assert row.additions == money("1200000")
    assert row.opening_cost == 0
    assert 0 < row.charge < full_year


def test_depreciation_never_runs_below_residual_value():
    asset = FixedAsset(
        "FA-3",
        "Nearly written off",
        "Equipment",
        money("100000"),
        date(2018, 1, 1),
        DepreciationMethod.STRAIGHT_LINE,
        Decimal("25"),
        accumulated_depreciation=money("95000"),
        residual_value=money("10000"),
    )
    schedule = depreciate([asset], YEAR_START, YEAR_END)
    assert schedule.rows[0].charge == 0


def test_provision_posts_the_movement_not_the_closing_balance(classified, taxonomy):
    # Ledger already carries a 200,000 provision; ageing requires 340,000.
    classified.lines.append(
        TrialBalanceLine(
            Account(
                "1055",
                "Provision for doubtful debts",
                element=taxonomy["BS.CA.PROV_DOUBTFUL"].element,
                line_code="BS.CA.PROV_DOUBTFUL",
            ),
            money("-200000"),
        )
    )
    # Keep the trial balance in balance so the fixture stays honest.
    classified.by_code("3020").balance = money("-170000")

    result = run(
        classified,
        [
            DoubtfulDebtProvision(
                [DebtorBalance("Beta Mills", money("340000"), date(2024, 3, 1))], YEAR_END
            )
        ],
        taxonomy,
    )
    assert result.entries[0].amount == money("140000")


def test_surplus_provision_is_written_back(classified, taxonomy):
    classified.lines.append(
        TrialBalanceLine(
            Account(
                "1055",
                "Provision for doubtful debts",
                element=taxonomy["BS.CA.PROV_DOUBTFUL"].element,
                line_code="BS.CA.PROV_DOUBTFUL",
            ),
            money("-500000"),
        )
    )
    classified.by_code("3020").balance = money("130000")

    result = run(
        classified,
        [
            DoubtfulDebtProvision(
                [DebtorBalance("Beta Mills", money("340000"), date(2024, 3, 1))], YEAR_END
            )
        ],
        taxonomy,
    )
    entry = result.entries[0]
    assert entry.amount == money("160000")
    # Written back: the provision account is debited, the expense credited.
    assert entry.movement_on("AJE-ECL-PROV") > 0


def test_minimum_turnover_tax_applies_to_a_loss_making_company(classified, taxonomy):
    classified.by_code("5010").balance = money("4500000")
    classified.by_code("3020").balance = money("-2270000")
    assert classified.parity_delta == 0

    result = run(classified, [WorkersProfitParticipation(), TaxProvision()], taxonomy)
    tax = result.entry("AJE-06")
    # No profit, so 1.25% of the 4,200,000 turnover is charged regardless.
    assert tax.amount == money("52500.00")
    assert "minimum tax" in tax.narration


def test_wppf_is_skipped_when_there_is_no_profit(classified, taxonomy):
    classified.by_code("5010").balance = money("4500000")
    classified.by_code("3020").balance = money("-2270000")

    result = run(classified, [WorkersProfitParticipation(), TaxProvision()], taxonomy)
    assert "AJE-05" in result.skipped


def test_manual_entries_must_balance(taxonomy, classified):
    bad = ManualAdjustment(
        "M-1",
        "Reclassification",
        "Reclassify a misposted balance",
        (
            Posting("6010", "Salaries", "PL.ADMIN", Side.DEBIT, money("1000")),
            Posting("2010", "Creditors", "BS.CL.TRADE_PAYABLES", Side.CREDIT, money("900")),
        ),
    )
    with pytest.raises(ValueError, match="out by"):
        run(classified, [bad], taxonomy)


def test_prepayment_release_is_pro_rated_over_the_contract_period():
    contract = PrepaidContract(
        "PP-1",
        "Insurance",
        money("120000"),
        date(2025, 1, 1),
        date(2025, 12, 31),
        "PL.ADMIN",
    )
    # Half the cover falls inside the year end 30 June 2025.
    released = contract.released(YEAR_START, YEAR_END)
    assert money("55000") < released < money("65000")
    assert contract.unexpired(YEAR_END) == money("120000") - released
