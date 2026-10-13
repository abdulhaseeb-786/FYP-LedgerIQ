from datetime import date
from decimal import Decimal

import pytest

from ledgeriq.money import money
from ledgeriq.recon import Category, Entry, LineItem, Verdict, match, reconcile

AS_AT = date(2025, 6, 30)

CASH_BOOK = [
    Entry("CB-1", money("-125000"), date(2025, 6, 20), "Cheque 88123 to Alpha Traders"),
    Entry("CB-2", money("-48000"), date(2025, 6, 26), "Cheque 88124 to Delta Supplies"),
    Entry("CB-3", money("310000"), date(2025, 6, 28), "Receipt from Beta Mills"),
    Entry("CB-4", money("-92000"), date(2025, 6, 29), "Cheque 88125 salaries"),
    Entry("CB-5", money("60000"), date(2025, 6, 27), "Cash sales deposit"),
    Entry("CB-6", money("40000"), date(2025, 6, 27), "Cash sales deposit branch"),
]

BANK = [
    Entry("BK-1", money("-125000"), date(2025, 6, 23), "CHQ 88123 CLG"),
    Entry("BK-2", money("310000"), date(2025, 6, 30), "FT-IBFT-00291 INWARD"),
    Entry("BK-3", money("100000"), date(2025, 6, 28), "CASH DEP CONSOLIDATED"),
    Entry("BK-4", money("-1450"), date(2025, 6, 30), "SERVICE CHARGES JUN"),
    Entry("BK-5", money("18000"), date(2025, 6, 30), "PROFIT ON DEPOSIT"),
]


@pytest.fixture
def brs():
    return reconcile(
        BANK,
        CASH_BOOK,
        as_at=AS_AT,
        bank_balance=money("301550"),
        cash_book_balance=money("145000"),
    )


def test_a_cheque_number_on_both_sides_drives_the_match(brs):
    matched = brs.matching.for_left("CB-1")
    assert matched.right == ("BK-1",)
    assert any("88123" in reason for reason in matched.reasons)


def test_a_five_day_clearing_window_is_tolerated(brs):
    # CB-1 written on the 20th, cleared on the 23rd.
    assert brs.matching.for_left("CB-1") is not None


def test_several_receipts_match_one_consolidated_lodgement(brs):
    split = brs.matching.for_left("CB-5")
    assert split is not None
    assert split.is_split
    assert set(split.left) == {"CB-5", "CB-6"}
    assert split.right == ("BK-3",)


def test_unmatched_items_are_classified_by_side_and_direction(brs):
    categories = {item.entry.ref: item.category for item in brs.items}
    assert categories["CB-2"] is Category.UNPRESENTED_CHEQUE
    assert categories["CB-4"] is Category.UNPRESENTED_CHEQUE
    assert categories["BK-4"] is Category.BANK_CHARGE
    assert categories["BK-5"] is Category.DIRECT_CREDIT


def test_the_statement_reconciles_to_nil(brs):
    assert brs.adjusted_bank_balance == brs.adjusted_cash_book_balance
    assert brs.residual == 0
    assert brs.is_reconciled


def test_signed_amounts_are_added_not_subtracted(brs):
    # Unpresented cheques are already negative; the bridge must not negate
    # them a second time.
    assert brs.unpresented_cheques == money("-140000")
    assert brs.adjusted_bank_balance == money("161550")


def test_an_amount_that_matches_nothing_is_left_unmatched():
    result = reconcile(
        [Entry("BK-1", money("500"), AS_AT, "UNKNOWN CREDIT")],
        [Entry("CB-1", money("700"), AS_AT, "Receipt")],
        as_at=AS_AT,
        bank_balance=money("500"),
        cash_book_balance=money("700"),
    )
    assert not result.matching.matches
    assert len(result.items) == 2


def test_a_date_outside_the_window_blocks_an_otherwise_perfect_match():
    result = reconcile(
        [Entry("BK-1", money("-5000"), date(2025, 6, 30), "CHQ 4001")],
        [Entry("CB-1", money("-5000"), date(2025, 5, 1), "Cheque 4001")],
        as_at=AS_AT,
        bank_balance=money("-5000"),
        cash_book_balance=money("-5000"),
        window_days=5,
    )
    assert not result.matching.matches


def test_competing_identical_amounts_are_assigned_globally():
    # Two identical cash book payments and two identical bank debits: every
    # entry must be used exactly once rather than one being matched twice.
    cash = [
        Entry("CB-1", money("-50000"), date(2025, 6, 10), "Cheque 9001"),
        Entry("CB-2", money("-50000"), date(2025, 6, 11), "Cheque 9002"),
    ]
    bank = [
        Entry("BK-1", money("-50000"), date(2025, 6, 12), "CHQ 9002"),
        Entry("BK-2", money("-50000"), date(2025, 6, 13), "CHQ 9001"),
    ]
    result = reconcile(
        bank, cash, as_at=AS_AT, bank_balance=money("-100000"), cash_book_balance=money("-100000")
    )
    assert len(result.matching.matches) == 2
    # The instrument numbers should win over the closer dates.
    assert result.matching.for_left("CB-1").right == ("BK-2",)
    assert result.matching.for_left("CB-2").right == ("BK-1",)


# --- Module 6 ---------------------------------------------------------------

ORDER = [
    LineItem("PO-1", "M8 Hex Bolts Zinc Plated", Decimal("100"), "carton", money("2400")),
    LineItem("PO-2", "Rubber Gasket 50mm", Decimal("40"), "box", money("1800")),
    LineItem("PO-3", "Steel Washers M8", Decimal("20"), "carton", money("960")),
]
RECEIPT = [
    LineItem("GRN-1", "M8 Hex Bolts", Decimal("60"), "carton", money("0")),
    LineItem("GRN-2", "Rubber Gaskets 50 mm", Decimal("40"), "box", money("0")),
]
INVOICE = [
    LineItem("INV-1", "M8 Hex Bolts Zinc", Decimal("1440"), "piece", money("100")),
    LineItem("INV-2", "Rubber Gasket 50mm", Decimal("40"), "box", money("1980")),
    LineItem("INV-3", "Delivery charges", Decimal("1"), "each", money("3500")),
]


@pytest.fixture
def three_way():
    return match(INVOICE, ORDER, RECEIPT)


def test_quantities_are_compared_in_a_common_base_unit(three_way):
    bolts = next(row for row in three_way.rows if "Bolts" in row.description)
    # 60 cartons received at 24 to the carton is 1,440 pieces invoiced.
    assert bolts.received == Decimal("1440.0000")
    assert bolts.invoiced == Decimal("1440.0000")
    assert bolts.quantity_variance == 0


def test_a_unit_of_measure_difference_is_reported_not_treated_as_a_variance(three_way):
    bolts = next(row for row in three_way.rows if "Bolts" in row.description)
    assert bolts.verdict is Verdict.MATCHED
    assert any("base units" in note for note in bolts.notes)


def test_a_unit_price_overcharge_is_caught(three_way):
    gasket = next(row for row in three_way.rows if "Gasket" in row.description)
    assert gasket.verdict is Verdict.PRICE_VARIANCE
    assert gasket.price_variance > 0
    assert gasket.value_variance > 0


def test_an_invoice_line_with_no_order_is_flagged(three_way):
    delivery = next(row for row in three_way.rows if "Delivery" in row.description)
    assert delivery.verdict is Verdict.NOT_ORDERED


def test_an_ordered_line_never_invoiced_is_surfaced(three_way):
    washers = next(row for row in three_way.rows if "Washers" in row.description)
    assert washers.verdict is Verdict.NOT_INVOICED


def test_the_total_exposure_is_quantified(three_way):
    assert three_way.total_variance > 0
    assert len(three_way.exceptions) == 3


def test_over_invoicing_against_goods_received_is_caught():
    order = [LineItem("PO-1", "Widget", Decimal("100"), "each", money("10"))]
    receipt = [LineItem("GRN-1", "Widget", Decimal("80"), "each", money("0"))]
    invoice = [LineItem("INV-1", "Widget", Decimal("100"), "each", money("10"))]

    result = match(invoice, order, receipt)
    row = result.rows[0]
    assert row.verdict is Verdict.OVER_DELIVERED
    assert row.quantity_variance == Decimal("20.0000")
    assert row.value_variance == money("200")


def test_partial_invoicing_is_distinguished_from_over_invoicing():
    order = [LineItem("PO-1", "Widget", Decimal("100"), "each", money("10"))]
    receipt = [LineItem("GRN-1", "Widget", Decimal("100"), "each", money("0"))]
    invoice = [LineItem("INV-1", "Widget", Decimal("60"), "each", money("10"))]

    result = match(invoice, order, receipt)
    assert result.rows[0].verdict is Verdict.PARTIAL_DELIVERY


def test_a_clean_transaction_produces_no_exceptions():
    order = [LineItem("PO-1", "Widget", Decimal("10"), "each", money("100"))]
    receipt = [LineItem("GRN-1", "Widget", Decimal("10"), "each", money("0"))]
    invoice = [LineItem("INV-1", "Widget", Decimal("10"), "each", money("100"))]

    result = match(invoice, order, receipt)
    assert result.clean_rate == 1.0
    assert not result.exceptions
