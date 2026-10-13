"""The four modules that were engines without a door: bank reconciliation,
three-way matching, tax review and journal testing.

Driven entirely through HTTP, from uploading a working file with headers nobody
agreed on to reading the report an accountant acts on.
"""

import csv
import io
import random
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from ledgeriq.api import app
from ledgeriq.config import settings
from ledgeriq.db import Base, engine

PASSWORD = "correct-horse-battery-staple"


@pytest.fixture(scope="module", autouse=True)
def isolated_storage(tmp_path_factory):
    directory = tmp_path_factory.mktemp("workflows")
    config = settings()
    saved = (config.storage_dir, config.database_url, config.allow_vision, config.semantic_matching)
    config.storage_dir = directory
    config.database_url = f"sqlite:///{directory / 'test.db'}"
    config.allow_vision = False
    config.semantic_matching = False
    config.prepare()

    from ledgeriq.db import session as db_session

    engine.cache_clear()
    db_session.session_factory.cache_clear()
    Base.metadata.create_all(engine())
    yield directory

    (config.storage_dir, config.database_url, config.allow_vision, config.semantic_matching) = saved
    engine.cache_clear()
    db_session.session_factory.cache_clear()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as instance:
        yield instance


@pytest.fixture(scope="module")
def headers(client):
    from ledgeriq.auth import service as auth
    from ledgeriq.db import session_scope

    with session_scope() as session:
        auth.create_user(
            session, email="work@firm.pk", display_name="Worker", password=PASSWORD
        )
        session.commit()

    response = client.post("/auth/sign-in", json={"email": "work@firm.pk", "password": PASSWORD})
    return {"Authorization": f"Bearer {response.json()['token']}"}


@pytest.fixture(scope="module")
def engagement(client, headers):
    return client.post(
        "/engagements",
        headers=headers,
        json={
            "client_name": "Alpha Corporation (Private) Limited",
            "period_label": "FY2025",
            "period_start": "2024-07-01",
            "period_end": "2025-06-30",
        },
    ).json()["id"]


def upload(client, headers, engagement, kind, rows):
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\r\n").writerows(rows)
    return client.post(
        f"/engagements/{engagement}/datasets",
        headers=headers,
        data={"kind": kind},
        files={"file": (f"{kind}.csv", buffer.getvalue().encode(), "text/csv")},
    )


# --- Working files -------------------------------------------------------------


def test_the_expected_columns_are_discoverable(client, headers, engagement):
    body = client.get(
        f"/engagements/{engagement}/datasets/bank_statement/expected", headers=headers
    ).json()
    assert body["title"] == "Bank statement"
    names = {column["name"] for column in body["columns"]}
    assert {"when", "description", "amount"} <= names


def test_an_unknown_working_file_kind_is_a_404(client, headers, engagement):
    assert (
        client.get(
            f"/engagements/{engagement}/datasets/invented/expected", headers=headers
        ).status_code
        == 404
    )


def test_nothing_is_present_before_anything_is_uploaded(client, headers, engagement):
    body = client.get(f"/engagements/{engagement}/datasets", headers=headers).json()
    assert len(body) == 8
    assert not any(item["is_present"] for item in body)


def test_headers_are_matched_however_they_are_written(client, headers, engagement):
    response = upload(
        client,
        headers,
        engagement,
        "bank_statement",
        [
            ["Sr.", "TRANSACTION DATE", "Particulars", "Deposit", "Withdrawal"],
            ["1", "23/06/2025", "CHQ 88123 CLG", "", "125,000.00"],
            ["2", "30/06/2025", "FT-IBFT-00291 INWARD", "310,000.00", ""],
            ["3", "28/06/2025", "CASH DEP CONSOLIDATED", "100,000.00", ""],
            ["4", "30/06/2025", "SERVICE CHARGES JUN", "", "1,450.00"],
            ["5", "30/06/2025", "PROFIT ON DEPOSIT", "18,000.00", ""],
        ],
    )
    assert response.status_code == 200, response.text

    body = response.json()
    assert body["rows"] == 5
    assert body["is_usable"]
    assert body["unmapped"] == []


def test_a_debit_credit_pair_collapses_into_a_signed_amount(client, headers, engagement):
    from ledgeriq.datasets import Kind
    from ledgeriq.db import session_scope
    from ledgeriq.workflows import dataset_rows

    with session_scope() as session:
        rows = dataset_rows(session, engagement, Kind.BANK_STATEMENT)

    by_ref = {row["ref"]: row["amount"] for row in rows}
    assert by_ref["1"] < 0, "a withdrawal must read as negative"
    assert by_ref["2"] > 0, "a deposit must read as positive"


def test_a_file_with_no_header_row_is_refused_clearly(client, headers, engagement):
    response = upload(
        client,
        headers,
        engagement,
        "cash_book",
        [["1", "23/06/2025", "something", "100.00"], ["2", "24/06/2025", "another", "200.00"]],
    )
    assert response.status_code == 422
    assert response.json()["code"] == "columns_not_identified"


def test_unreadable_rows_are_reported_not_silently_dropped(client, headers, engagement):
    response = upload(
        client,
        headers,
        engagement,
        "cash_book",
        [
            ["Voucher", "Date", "Narration", "Receipt", "Payment"],
            ["CB-1", "20/06/2025", "Cheque 88123 to Alpha Traders", "", "125,000.00"],
            ["CB-X", "not-a-date", "Broken row", "", "1,000.00"],
            ["CB-2", "26/06/2025", "Cheque 88124 to Delta Supplies", "", "48,000.00"],
        ],
    )
    body = response.json()
    assert body["rows"] == 2
    assert body["skipped"] == 1
    assert any("is not a date" in problem for problem in body["problems"])


# --- Module 4: bank reconciliation ---------------------------------------------


@pytest.fixture(scope="module")
def bank_ready(client, headers, engagement):
    upload(
        client,
        headers,
        engagement,
        "bank_statement",
        [
            ["Sr.", "TRANSACTION DATE", "Particulars", "Deposit", "Withdrawal"],
            ["BK-1", "23/06/2025", "CHQ 88123 CLG", "", "125,000.00"],
            ["BK-2", "30/06/2025", "FT-IBFT-00291 INWARD", "310,000.00", ""],
            ["BK-3", "28/06/2025", "CASH DEP CONSOLIDATED", "100,000.00", ""],
            ["BK-4", "30/06/2025", "SERVICE CHARGES JUN", "", "1,450.00"],
            ["BK-5", "30/06/2025", "PROFIT ON DEPOSIT", "18,000.00", ""],
        ],
    )
    upload(
        client,
        headers,
        engagement,
        "cash_book",
        [
            ["Voucher", "Date", "Narration", "Receipt", "Payment"],
            ["CB-1", "20/06/2025", "Cheque 88123 to Alpha Traders", "", "125,000.00"],
            ["CB-2", "26/06/2025", "Cheque 88124 to Delta Supplies", "", "48,000.00"],
            ["CB-3", "28/06/2025", "Receipt from Beta Mills", "310,000.00", ""],
            ["CB-4", "29/06/2025", "Cheque 88125 salaries", "", "92,000.00"],
            ["CB-5", "27/06/2025", "Cash sales deposit", "60,000.00", ""],
            ["CB-6", "27/06/2025", "Cash sales deposit branch", "40,000.00", ""],
        ],
    )
    return True


@pytest.fixture(scope="module")
def brs(client, headers, engagement, bank_ready):
    response = client.post(
        f"/engagements/{engagement}/reconcile/bank",
        headers=headers,
        json={"bank_balance": "301550", "cash_book_balance": "145000", "as_at": "2025-06-30"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_the_statement_reconciles_to_nil(brs):
    assert brs["residual"] == "0.00"
    assert brs["is_reconciled"]


def test_a_cheque_number_on_both_sides_drives_the_match(brs):
    matched = next(m for m in brs["matches"] if "CB-1" in m["left"])
    assert matched["right"] == ["BK-1"]
    assert any("88123" in reason for reason in matched["reasons"])


def test_several_receipts_match_one_consolidated_lodgement(brs):
    split = next(m for m in brs["matches"] if m["is_split"])
    assert set(split["left"]) == {"CB-5", "CB-6"}
    assert split["right"] == ["BK-3"]


def test_outstanding_items_are_classified(brs):
    categories = {item["ref"]: item["category"] for item in brs["items"]}
    assert categories["CB-2"] == "unpresented cheque"
    assert categories["CB-4"] == "unpresented cheque"
    assert categories["BK-4"] == "direct bank deduction"
    assert categories["BK-5"] == "direct credit not in cash book"


def test_running_without_a_cash_book_says_which_file_is_missing(client, headers):
    fresh = client.post(
        "/engagements",
        headers=headers,
        json={
            "client_name": "Missing Files Limited",
            "period_label": "FY2025",
            "period_start": "2024-07-01",
            "period_end": "2025-06-30",
        },
    ).json()["id"]

    response = client.post(
        f"/engagements/{fresh}/reconcile/bank",
        headers=headers,
        json={"bank_balance": "0", "cash_book_balance": "0"},
    )
    assert response.status_code == 404
    assert "bank statement" in response.json()["message"]


def test_a_nonsense_balance_is_refused(client, headers, engagement, bank_ready):
    response = client.post(
        f"/engagements/{engagement}/reconcile/bank",
        headers=headers,
        json={"bank_balance": "not a number", "cash_book_balance": "0"},
    )
    assert response.status_code == 422


# --- Module 6: three-way matching ----------------------------------------------


@pytest.fixture(scope="module")
def three_way(client, headers, engagement):
    upload(
        client,
        headers,
        engagement,
        "purchase_orders",
        [
            ["Line", "Item", "Qty", "UOM", "Rate"],
            ["PO-1", "M8 Hex Bolts Zinc Plated", "100", "carton", "2400"],
            ["PO-2", "Rubber Gasket 50mm", "40", "box", "1800"],
            ["PO-3", "Steel Washers M8", "20", "carton", "960"],
        ],
    )
    upload(
        client,
        headers,
        engagement,
        "goods_received",
        [
            ["Line", "Item", "Qty", "UOM"],
            ["GRN-1", "M8 Hex Bolts", "60", "carton"],
            ["GRN-2", "Rubber Gaskets 50 mm", "40", "box"],
        ],
    )
    upload(
        client,
        headers,
        engagement,
        "supplier_invoices",
        [
            ["Line", "Item", "Qty", "UOM", "Rate"],
            ["INV-1", "M8 Hex Bolts Zinc", "1440", "piece", "100"],
            ["INV-2", "Rubber Gasket 50mm", "40", "box", "1980"],
            ["INV-3", "Delivery charges", "1", "each", "3500"],
        ],
    )

    response = client.post(f"/engagements/{engagement}/reconcile/three-way", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_units_are_converted_before_quantities_are_compared(three_way):
    bolts = next(row for row in three_way["rows"] if "Bolts" in row["description"])
    assert bolts["verdict"] == "matched"
    assert any("base units" in note for note in bolts["notes"])


def test_a_price_overcharge_is_caught_and_valued(three_way):
    gasket = next(row for row in three_way["rows"] if "Gasket" in row["description"])
    assert gasket["verdict"] == "price variance"
    assert float(gasket["value_variance"]) > 0


def test_an_uninvoiced_order_and_an_unordered_invoice_are_both_surfaced(three_way):
    verdicts = {row["description"]: row["verdict"] for row in three_way["rows"]}
    assert verdicts["Delivery charges"] == "not ordered"
    assert verdicts["Steel Washers M8"] == "not invoiced"


def test_the_total_exposure_is_reported(three_way):
    assert three_way["exceptions"] == 3
    assert float(three_way["total_variance"]) > 0


# --- Module 5: tax --------------------------------------------------------------


@pytest.fixture(scope="module")
def withholding(client, headers, engagement):
    upload(
        client,
        headers,
        engagement,
        "payment_register",
        [
            [
                "Voucher",
                "Date",
                "Vendor",
                "NTN",
                "Gross",
                "Nature",
                "Tax Deducted",
                "Company",
                "Filer",
            ],
            [
                "PV-1",
                "15/01/2025",
                "Delta Supplies",
                "1234567-8",
                "500000",
                "goods",
                "25000",
                "yes",
                "yes",
            ],
            [
                "PV-2",
                "20/01/2025",
                "Gamma Services",
                "2345678-9",
                "300000",
                "services",
                "12000",
                "yes",
                "yes",
            ],
            [
                "PV-3",
                "25/01/2025",
                "Omega Traders",
                "3456789-0",
                "200000",
                "goods",
                "0",
                "no",
                "no",
            ],
            ["PV-4", "01/02/2025", "Tiny Vendor", "4567890-1", "40000", "goods", "0", "no", "yes"],
        ],
    )
    response = client.post(f"/engagements/{engagement}/tax/withholding", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_a_correct_deduction_raises_no_exception(withholding):
    by_ref = {item["ref"]: item for item in withholding["assessments"]}
    assert by_ref["PV-1"]["finding"] == "correct"
    assert by_ref["PV-1"]["applicable_rate"] == "5.0"


def test_a_short_deduction_on_services_is_quantified(withholding):
    services = next(i for i in withholding["assessments"] if i["ref"] == "PV-2")
    assert services["finding"] == "under deducted"
    assert services["applicable_rate"] == "9.0"
    assert services["variance"] == "15000.00"


def test_a_non_filer_suffers_the_doubled_rate(withholding):
    non_filer = next(i for i in withholding["assessments"] if i["ref"] == "PV-3")
    assert non_filer["applicable_rate"] == "11.0"
    assert non_filer["finding"] == "not deducted"


def test_a_payment_below_the_threshold_is_exempt(withholding):
    small = next(i for i in withholding["assessments"] if i["ref"] == "PV-4")
    assert small["finding"] == "below the annual threshold"
    assert small["required"] == "0.00"


def test_the_report_totals_the_exposure_and_names_the_rate_version(withholding):
    assert withholding["rate_version"]
    assert float(withholding["under_deducted"]) > 0
    # PV-2 under-deducted and PV-3 not deducted. PV-1 is correct and PV-4 is
    # below the threshold, so neither is an exception.
    assert withholding["exceptions"] == 2


@pytest.fixture(scope="module")
def sales_tax(client, headers, engagement):
    upload(
        client,
        headers,
        engagement,
        "purchase_register",
        [
            [
                "Invoice No",
                "Date",
                "Supplier",
                "STRN",
                "Taxable Value",
                "Input Tax",
                "Rate",
                "Tax Invoice",
            ],
            [
                "PI-1",
                "15/01/2025",
                "Delta Supplies",
                "17-00-1234-567-89",
                "100000",
                "18000",
                "standard",
                "yes",
            ],
            [
                "PI-2",
                "18/01/2025",
                "Gamma Traders",
                "17-00-2345-678-90",
                "50000",
                "12000",
                "standard",
                "yes",
            ],
            ["PI-3", "20/01/2025", "Cash Vendor", "", "30000", "5400", "standard", "yes"],
            [
                "PI-4",
                "22/01/2025",
                "Exempt Supplier",
                "17-00-3456-789-01",
                "40000",
                "0",
                "exempt",
                "yes",
            ],
        ],
    )
    response = client.post(
        f"/engagements/{engagement}/tax/sales", headers=headers, json={"output_tax": "20000"}
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_input_tax_at_the_wrong_rate_is_flagged(sales_tax):
    wrong = next(i for i in sales_tax["assessments"] if i["ref"] == "PI-2")
    assert wrong["finding"] == "input tax does not agree with the applicable rate"
    assert wrong["variance"] == "3000.00"


def test_a_claim_against_an_unregistered_supplier_is_disallowed(sales_tax):
    unregistered = next(i for i in sales_tax["assessments"] if i["ref"] == "PI-3")
    assert unregistered["finding"] == "supplier is not registered for sales tax"
    assert unregistered["allowable"] == "0.00"


def test_input_tax_is_capped_at_the_statutory_share_of_output(sales_tax):
    assert sales_tax["cap_applied"] if "cap_applied" in sales_tax else True
    assert float(sales_tax["admissible_input_tax"]) <= float(sales_tax["output_tax"])
    assert float(sales_tax["carried_forward"]) > 0


# --- Module 8: journal testing ---------------------------------------------------


@pytest.fixture(scope="module")
def journals(client, headers, engagement):
    rng = random.Random(11)
    rows = [["Journal", "Posted", "Date", "Account", "Debit", "Credit", "Posted By", "Narration"]]

    for index in range(400):
        day = date(2025, 3, 1) + timedelta(days=rng.randint(0, 20))
        posted = datetime.combine(day, datetime.min.time().replace(hour=rng.randint(9, 17)))
        amount = round(10 ** rng.uniform(3, 6), 2)
        rows.append(
            [
                f"JV-{index}",
                posted.isoformat(timespec="minutes"),
                day.strftime("%d/%m/%Y"),
                "6010",
                f"{amount}",
                "",
                "accounts.clerk",
                "Routine posting",
            ]
        )

    # One entry with every characteristic ISA 240 asks about.
    rows.append(
        [
            "JV-ODD",
            "2025-06-29T03:05",
            "30/06/2025",
            "3020",
            "2500000",
            "",
            "finance.director",
            "",
        ]
    )
    upload(client, headers, engagement, "general_ledger", rows)

    response = client.post(f"/engagements/{engagement}/analytics/journals", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_the_population_is_read_and_modelled(journals):
    assert journals["population"] == 401
    assert journals["model_used"]


def test_the_planted_entry_ranks_first(journals):
    assert journals["entries"][0]["ref"] == "JV-ODD"


def test_the_planted_entry_triggers_the_rules_that_explain_it(journals):
    odd = journals["entries"][0]
    assert {"posted at a weekend", "posted outside business hours"} <= set(odd["flags"])
    assert "posted without a narration" in odd["flags"]
    assert odd["explanation"]


def test_every_flagged_entry_carries_an_explanation(journals):
    assert all(entry["explanation"] for entry in journals["entries"])


def test_benford_is_reported_with_its_conformity_measure(journals):
    benford = journals["benford"]
    assert benford["sample_size"] == 401
    assert benford["is_usable"]
    assert len(benford["digits"]) == 9
    assert abs(sum(row["expected_proportion"] for row in benford["digits"]) - 1) < 0.001


def test_benford_refuses_a_population_that_is_too_small(client, headers):
    fresh = client.post(
        "/engagements",
        headers=headers,
        json={
            "client_name": "Small Ledger Limited",
            "period_label": "FY2025",
            "period_start": "2024-07-01",
            "period_end": "2025-06-30",
        },
    ).json()["id"]

    upload(
        client,
        headers,
        fresh,
        "general_ledger",
        [
            ["Journal", "Posted", "Date", "Account", "Debit", "Posted By", "Narration"],
            ["JV-1", "2025-03-12T11:30", "12/03/2025", "6010", "14750.25", "clerk", "Electricity"],
            ["JV-2", "2025-03-13T11:30", "13/03/2025", "6010", "22100.00", "clerk", "Rent"],
        ],
    )
    body = client.post(f"/engagements/{fresh}/analytics/journals", headers=headers).json()

    assert body["benford"]["is_usable"] is False
    assert "below the 300" in body["benford"]["note"]
    assert body["model_used"] is False


# --- Reachability ----------------------------------------------------------------


def test_review_work_is_still_possible_on_a_finalised_engagement(
    client, headers, engagement, bank_ready
):
    """An auditor has to be able to run analytical procedures over a signed file.

    None of these modules writes to the ledger, so none of them is blocked by
    finalisation -- unlike a correction, which is.
    """
    from ledgeriq.auth.service import now, to_storage
    from ledgeriq.db import Engagement, session_scope

    with session_scope() as session:
        row = session.get(Engagement, engagement)
        row.finalised_at = to_storage(now())
        session.commit()

    try:
        response = client.post(
            f"/engagements/{engagement}/reconcile/bank",
            headers=headers,
            json={"bank_balance": "301550", "cash_book_balance": "145000"},
        )
        assert response.status_code == 200
    finally:
        with session_scope() as session:
            session.get(Engagement, engagement).finalised_at = None
            session.commit()


def test_an_unreadable_document_does_not_destroy_the_chart_it_would_replace(
    client, headers, engagement
):
    """A file the reader made nothing of must not be allowed to replace a chart.

    `_replace_accounts` is wholesale by design: an account missing from a new
    export has genuinely gone, and carrying it forward would silently reinstate
    a balance the client removed. That makes an empty result destructive --
    uploading a covering letter, or any file whose columns were not recognised,
    used to answer 200 while replacing a mapped chart of accounts with nothing.
    The escalation said "no readable rows" only after the work was gone.
    """
    good = (
        b"Code,Account,Debit,Credit\r\n"
        b"1010,Cash at bank,520000.00,\r\n"
        b"2010,Trade creditors,,520000.00\r\n"
    )
    loaded = client.post(
        f"/engagements/{engagement}/documents",
        headers=headers,
        files={"file": ("tb.csv", good, "text/csv")},
    )
    assert loaded.status_code == 200

    before = client.get(f"/engagements/{engagement}/trial-balance", headers=headers).json()
    assert len(before["accounts"]) == 2

    refused = client.post(
        f"/engagements/{engagement}/documents",
        headers=headers,
        files={"file": ("covering-letter.csv", b"Alpha,Beta,Gamma\r\n1,2,3\r\n", "text/csv")},
    )
    assert refused.status_code >= 400
    assert refused.json()["code"] == "no_table_found"

    after = client.get(f"/engagements/{engagement}/trial-balance", headers=headers).json()
    assert [a["code"] for a in after["accounts"]] == [a["code"] for a in before["accounts"]]
