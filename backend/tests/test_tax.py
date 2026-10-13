from datetime import date
from decimal import Decimal

import pytest

from ledgeriq.money import ZERO, money
from ledgeriq.tax import Finding, Payment, load, review
from ledgeriq.tax.rates import RateNotFound
from ledgeriq.tax.sales_tax import InputFinding, PurchaseLine
from ledgeriq.tax.sales_tax import review as sales_tax_review

YEAR_START = date(2024, 7, 1)
YEAR_END = date(2025, 6, 30)


@pytest.fixture(scope="module")
def rates():
    return load()


def payment(**kwargs) -> Payment:
    defaults = dict(
        ref="PV-1",
        payee="Delta Supplies",
        payee_ntn="1234567-8",
        when=date(2025, 1, 15),
        gross_amount=money("500000"),
        category="goods",
        tax_deducted=money("25000"),
        payee_is_company=True,
        payee_on_active_list=True,
    )
    return Payment(**{**defaults, **kwargs})


def run(payments):
    return review(payments, period_start=YEAR_START, period_end=YEAR_END)


def test_rates_are_resolved_by_transaction_date_not_by_latest(rates):
    rate = rates.withholding_for("goods", date(2025, 1, 15))
    assert rate.section == "153(1)(a)"
    with pytest.raises(RateNotFound):
        rates.withholding_for("goods", date(2020, 1, 1))


def test_a_correct_deduction_raises_no_exception():
    report = run([payment()])
    assert report.assessments[0].finding is Finding.CORRECT
    assert report.exceptions == []


def test_a_company_on_the_active_list_gets_the_lower_rate():
    report = run([payment()])
    assert report.assessments[0].applicable_rate == Decimal("5.0")


def test_a_payee_off_the_active_list_suffers_double():
    report = run([payment(payee_on_active_list=False, tax_deducted=money("25000"))])
    assessment = report.assessments[0]
    assert assessment.applicable_rate == Decimal("10.0")
    assert assessment.required == money("50000")
    assert assessment.finding is Finding.UNDER_DEDUCTED
    assert assessment.variance == money("25000")


def test_an_individual_is_taxed_at_a_different_rate_from_a_company():
    report = run([payment(payee_is_company=False, tax_deducted=money("27500"))])
    assert report.assessments[0].applicable_rate == Decimal("5.5")
    assert report.assessments[0].finding is Finding.CORRECT


def test_services_attract_a_higher_rate_than_goods():
    goods = run([payment(category="goods")]).assessments[0]
    services = run([payment(category="services", tax_deducted=money("45000"))]).assessments[0]
    assert services.applicable_rate > goods.applicable_rate


def test_a_missing_deduction_is_distinguished_from_a_short_one():
    nothing = run([payment(tax_deducted=money("0"))]).assessments[0]
    short = run([payment(tax_deducted=money("20000"))]).assessments[0]
    assert nothing.finding is Finding.NOT_DEDUCTED
    assert short.finding is Finding.UNDER_DEDUCTED


def test_over_deduction_is_reported_too():
    report = run([payment(tax_deducted=money("40000"))])
    assessment = report.assessments[0]
    assert assessment.finding is Finding.OVER_DEDUCTED
    assert assessment.variance < 0
    assert report.over_deducted == money("15000")


def test_payments_below_the_annual_threshold_are_exempt():
    report = run([payment(gross_amount=money("40000"), tax_deducted=money("0"))])
    assert report.assessments[0].finding is Finding.EXEMPT
    assert report.assessments[0].required == 0


def test_the_threshold_applies_to_the_aggregate_not_to_each_payment():
    # Three payments of 30,000 to one payee: the first two sit inside the
    # 75,000 threshold, the third takes the aggregate past it and the whole
    # 90,000 becomes liable at that point.
    payments = [
        payment(ref="PV-1", when=date(2024, 8, 1), gross_amount=money("30000"), tax_deducted=ZERO),
        payment(ref="PV-2", when=date(2024, 9, 1), gross_amount=money("30000"), tax_deducted=ZERO),
        payment(ref="PV-3", when=date(2024, 10, 1), gross_amount=money("30000"), tax_deducted=ZERO),
    ]
    report = run(payments)
    findings = [a.finding for a in report.assessments]
    assert findings[:2] == [Finding.EXEMPT, Finding.EXEMPT]

    crossing = report.assessments[2]
    assert crossing.finding is Finding.NOT_DEDUCTED
    # 5% of the whole 90,000 aggregate, not of the 30,000 payment.
    assert crossing.required == money("4500")
    assert "aggregate" in crossing.workings


def test_the_threshold_is_tracked_per_payee():
    payments = [
        payment(ref="PV-1", payee_ntn="1111111-1", gross_amount=money("40000"), tax_deducted=ZERO),
        payment(ref="PV-2", payee_ntn="2222222-2", gross_amount=money("40000"), tax_deducted=ZERO),
    ]
    report = run(payments)
    assert all(a.finding is Finding.EXEMPT for a in report.assessments)


def test_an_unrecognised_category_is_reported_rather_than_guessed():
    report = run([payment(category="mystery")])
    assert report.assessments[0].finding is Finding.UNKNOWN_CATEGORY


def test_the_report_totals_the_exposure():
    report = run(
        [
            payment(ref="PV-1", tax_deducted=money("20000")),
            payment(ref="PV-2", payee_ntn="9999999-9", tax_deducted=money("30000")),
        ]
    )
    assert report.under_deducted == money("5000")
    assert report.over_deducted == money("5000")
    assert report.compliance_rate == 0.0


def test_workings_name_the_section_and_the_basis():
    report = run([payment()])
    workings = report.assessments[0].workings
    assert "153(1)(a)" in workings
    assert "active taxpayer list" in workings


# --- Sales tax --------------------------------------------------------------


def purchase(**kwargs) -> PurchaseLine:
    defaults = dict(
        ref="PI-1",
        supplier="Delta Supplies",
        supplier_strn="17-00-1234-567-89",
        when=date(2025, 1, 15),
        taxable_value=money("100000"),
        input_tax_claimed=money("18000"),
        rate_code="standard",
        has_tax_invoice=True,
    )
    return PurchaseLine(**{**defaults, **kwargs})


def sales_run(lines, output_tax=money("50000")):
    return sales_tax_review(lines, period="Jan-2025", output_tax=output_tax)


def test_correct_input_tax_is_allowed():
    result = sales_run([purchase()])
    assert result.assessments[0].finding is InputFinding.ALLOWED
    assert result.assessments[0].allowable == money("18000")


def test_input_tax_at_the_wrong_rate_is_flagged():
    result = sales_run([purchase(input_tax_claimed=money("22000"))])
    assessment = result.assessments[0]
    assert assessment.finding is InputFinding.RATE_MISMATCH
    assert assessment.variance == money("4000")


def test_input_tax_on_an_exempt_supply_is_not_claimable():
    result = sales_run([purchase(rate_code="exempt", input_tax_claimed=money("5000"))])
    assert result.assessments[0].finding is InputFinding.NOT_CLAIMABLE
    assert result.assessments[0].allowable == 0


def test_a_claim_without_a_tax_invoice_is_disallowed():
    result = sales_run([purchase(has_tax_invoice=False)])
    assert result.assessments[0].finding is InputFinding.NO_INVOICE


def test_a_claim_against_an_unregistered_supplier_is_disallowed():
    result = sales_run([purchase(supplier_strn="")])
    assert result.assessments[0].finding is InputFinding.UNREGISTERED_SUPPLIER


def test_input_tax_is_capped_at_the_statutory_percentage_of_output():
    # Two standard-rated purchases give 36,000 allowable against 20,000 output
    # tax; only 90% of output tax can be set off, the rest carries forward.
    result = sales_run([purchase(ref="PI-1"), purchase(ref="PI-2")], output_tax=money("20000"))
    assert result.allowable_input_tax == money("36000")
    assert result.cap == money("18000")
    assert result.admissible_input_tax == money("18000")
    assert result.carried_forward == money("18000")
    assert result.net_payable == money("2000")


def test_over_claimed_input_tax_is_quantified():
    result = sales_run([purchase(input_tax_claimed=money("25000"))])
    assert result.over_claimed == money("7000")
