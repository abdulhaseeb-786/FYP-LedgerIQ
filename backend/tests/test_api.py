"""End to end through the HTTP surface, with authentication.

Two things are being proved here. The first is the pipeline: ingest a document,
map the chart, post the year-end adjustments, compile the statutory statements
and notes, and export a linked workbook -- without a GPU and without a network.

The second is that none of it is reachable without the right standing on the
right engagement. Those tests are the ones that matter for shipping this to a
firm, because a permission model enforced only in the interface is not enforced
at all.
"""

import csv
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from ledgeriq.api import app
from ledgeriq.config import settings
from ledgeriq.db import Base, engine

PASSWORD = "correct-horse-battery-staple"

TRIAL_BALANCE = [
    ["Code", "Account Description", "Debit", "Credit"],
    ["1010", "Cash At Bank", "520,000.00", ""],
    ["1050", "A/C Receivable - Local", "840,000.00", ""],
    ["1400", "Plant & Machinery", "2,000,000.00", ""],
    ["1410", "Motor Vehicles", "1,200,000.00", ""],
    ["1450", "Accum. Depreciation - Plant", "", "400,000.00"],
    ["2010", "Sundry Creditors", "", "1,810,000.00"],
    ["3010", "Paid Up Capital", "", "1,000,000.00"],
    ["3020", "Retained Earnings", "", "370,000.00"],
    ["4010", "Local Sales", "", "4,200,000.00"],
    ["5010", "Cost Of Goods Sold", "2,600,000.00", ""],
    ["6010", "Salaries & Wages", "620,000.00", ""],
    ["", "Total", "7,780,000.00", "7,780,000.00"],
]

FIXED_ASSETS = [
    {
        "ref": "FA-1",
        "description": "Plant and machinery",
        "category": "Plant and machinery",
        "cost": "2000000",
        "acquired": "2022-07-01",
        "method": "reducing_balance",
        "rate": "10",
        "accumulated_depreciation": "400000",
    },
    {
        "ref": "FA-2",
        "description": "Delivery van",
        "category": "Vehicles",
        "cost": "1200000",
        "acquired": "2025-01-01",
        "method": "straight_line",
        "rate": "20",
    },
]


# --- Application under test --------------------------------------------------


@pytest.fixture(scope="module", autouse=True)
def isolated_storage(tmp_path_factory):
    """Point the whole application at a scratch directory for this module."""
    directory = tmp_path_factory.mktemp("ledgeriq")
    config = settings()
    saved = (
        config.storage_dir,
        config.database_url,
        config.allow_vision,
        config.semantic_matching,
    )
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

    (
        config.storage_dir,
        config.database_url,
        config.allow_vision,
        config.semantic_matching,
    ) = saved
    engine.cache_clear()
    db_session.session_factory.cache_clear()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as instance:
        yield instance


@pytest.fixture
def anonymous():
    """A client that has never signed in.

    Needed because signing in also sets a session cookie, and the shared client
    would then pass authentication on requests that are supposed to fail.
    """
    with TestClient(app) as instance:
        yield instance


def make_user(email: str, *, admin: bool = False) -> str:
    from ledgeriq.auth import service as auth
    from ledgeriq.auth.permissions import OrgRole
    from ledgeriq.db import session_scope

    with session_scope() as session:
        user, _ = auth.create_user(
            session,
            email=email,
            display_name=email.split("@")[0].title(),
            password=PASSWORD,
            org_role=OrgRole.ADMIN if admin else OrgRole.MEMBER,
        )
        session.commit()
        return user.id


def sign_in(client, email: str) -> dict[str, str]:
    response = client.post("/auth/sign-in", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


@pytest.fixture(scope="module")
def partner(client):
    make_user("partner@firm.pk")
    return sign_in(client, "partner@firm.pk")


@pytest.fixture(scope="module")
def preparer_id():
    return make_user("preparer@firm.pk")


@pytest.fixture(scope="module")
def preparer(client, preparer_id):
    return sign_in(client, "preparer@firm.pk")


@pytest.fixture(scope="module")
def viewer_id():
    return make_user("viewer@firm.pk")


@pytest.fixture(scope="module")
def viewer(client, viewer_id):
    return sign_in(client, "viewer@firm.pk")


@pytest.fixture(scope="module")
def outsider(client):
    make_user("outsider@firm.pk")
    return sign_in(client, "outsider@firm.pk")


@pytest.fixture(scope="module")
def administrator(client):
    make_user("boss@firm.pk", admin=True)
    return sign_in(client, "boss@firm.pk")


@pytest.fixture(scope="module")
def csv_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("docs") / "trial-balance.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows(TRIAL_BALANCE)
    return path


@pytest.fixture(scope="module")
def engagement(client, partner, preparer_id, viewer_id):
    response = client.post(
        "/engagements",
        headers=partner,
        json={
            "client_name": "Alpha Corporation (Private) Limited",
            "period_label": "FY2025",
            "period_start": "2024-07-01",
            "period_end": "2025-06-30",
        },
    )
    assert response.status_code == 201, response.text
    identifier = response.json()["id"]

    for user_id, role in ((preparer_id, "preparer"), (viewer_id, "viewer")):
        assert (
            client.put(
                f"/engagements/{identifier}/team",
                headers=partner,
                json={"user_id": user_id, "role": role},
            ).status_code
            == 200
        )
    return identifier


# --- Unauthenticated ---------------------------------------------------------


def test_health_needs_no_session(client):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["version"]


def test_readiness_proves_the_database_and_reference_data(client):
    assert client.get("/ready").json() == {"status": "ready"}


@pytest.mark.parametrize(
    "method,path",
    [
        ("get", "/engagements"),
        ("post", "/engagements"),
        ("get", "/whoami"),
        ("get", "/admin/users"),
        ("get", "/engagements/anything/pack"),
    ],
)
def test_every_other_route_requires_a_session(anonymous, method, path):
    call = getattr(anonymous, method)
    response = call(path, json={}) if method == "post" else call(path)
    assert response.status_code == 401
    assert response.json()["code"] == "not_authenticated"


def test_a_forged_token_is_refused(anonymous):
    assert anonymous.get("/whoami", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_errors_carry_a_correlation_id_and_no_stack_trace(anonymous):
    response = anonymous.get("/whoami")
    assert "X-Correlation-Id" in response.headers
    assert set(response.json()) >= {"code", "category", "message"}
    assert "Traceback" not in response.text


def test_security_headers_are_present(client):
    headers = client.get("/health").headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"


# --- The pipeline ------------------------------------------------------------


def test_ingest_reads_the_document_and_reports_no_exceptions(
    client, engagement, preparer, csv_path
):
    with csv_path.open("rb") as handle:
        response = client.post(
            f"/engagements/{engagement}/documents",
            headers=preparer,
            files={"file": ("trial-balance.csv", handle, "text/csv")},
        )
    assert response.status_code == 200, response.text

    body = response.json()
    assert body["backend"] == "spreadsheet"
    assert body["rows"] == 12
    assert body["parity_delta"] == "0.00"
    assert body["violations"] == []
    assert body["escalations"] == []


def test_trial_balance_is_readable_and_balances(client, engagement, preparer):
    body = client.get(f"/engagements/{engagement}/trial-balance", headers=preparer).json()
    assert body["parity_delta"] == "0.00"
    assert body["total_debits"] == body["total_credits"]

    cash = next(row for row in body["accounts"] if row["code"] == "1010")
    assert cash["balance"] == "520000.00"
    assert cash["source"]["page"] == 1


def test_amounts_cross_the_wire_as_strings(client, engagement, preparer):
    body = client.get(f"/engagements/{engagement}/trial-balance", headers=preparer).json()
    assert all(isinstance(row["balance"], str) for row in body["accounts"])


def test_classification_maps_the_chart(client, engagement, preparer):
    body = client.post(f"/engagements/{engagement}/classify", headers=preparer).json()
    assert body["coverage"] == 1.0
    assert body["unresolved"] == 0

    by_code = {row["account_code"]: row for row in body["decisions"]}
    assert by_code["1050"]["line_code"] == "BS.CA.TRADE_DEBTS"
    assert by_code["4010"]["line_code"] == "PL.REVENUE"


def test_a_hand_mapped_account_survives_reclassification(client, engagement, preparer):
    assert (
        client.post(
            f"/engagements/{engagement}/reclassify",
            headers=preparer,
            json={"code": "6010", "line_code": "PL.DISTRIBUTION"},
        ).status_code
        == 200
    )
    client.post(f"/engagements/{engagement}/classify", headers=preparer)

    body = client.get(f"/engagements/{engagement}/trial-balance", headers=preparer).json()
    row = next(r for r in body["accounts"] if r["code"] == "6010")
    assert row["line_code"] == "PL.DISTRIBUTION"
    assert row["classified_by"] == "manual"

    # Put it back so later assertions run against the expected statements.
    client.post(
        f"/engagements/{engagement}/reclassify",
        headers=preparer,
        json={"code": "6010", "line_code": "PL.ADMIN"},
    )


def test_schedules_can_be_supplied(client, engagement, preparer):
    assert (
        client.put(
            f"/engagements/{engagement}/schedules",
            headers=preparer,
            json={"kind": "fixed_assets", "rows": FIXED_ASSETS},
        ).status_code
        == 204
    )
    assert (
        client.put(
            f"/engagements/{engagement}/schedules",
            headers=preparer,
            json={
                "kind": "accruals",
                "rows": [
                    {
                        "ref": "AC-1",
                        "description": "Audit fee",
                        "amount": "150000",
                        "expense_line": "PL.ADMIN",
                        "basis": "engagement letter",
                    }
                ],
            },
        ).status_code
        == 204
    )


def test_a_schedule_reads_back(client, engagement, preparer):
    body = client.get(f"/engagements/{engagement}/schedules/fixed_assets", headers=preparer).json()
    assert len(body["rows"]) == 2


def test_the_pack_compiles_and_balances(client, engagement, preparer):
    body = client.get(f"/engagements/{engagement}/pack", headers=preparer).json()
    assert body["is_issuable"], body["exceptions"]

    balance_sheet = next(s for s in body["statements"] if s["key"] == "balance_sheet")
    footer = {line["line_code"]: line["current"] for line in balance_sheet["footer"]}
    assert footer["COMPUTED.TOTAL_ASSETS"] == footer["COMPUTED.TOTAL_EQUITY_AND_LIABILITIES"]


def test_the_adjustments_ran_in_dependency_order(client, engagement, preparer):
    body = client.get(f"/engagements/{engagement}/pack", headers=preparer).json()
    refs = [entry["ref"] for entry in body["entries"]]
    assert "AJE-01" in refs
    assert "AJE-03" in refs
    assert refs.index("AJE-06") > refs.index("AJE-05")

    for entry in body["entries"]:
        lines = entry["lines"]
        debits = sum(Decimal(row["amount"]) for row in lines if row["side"] == "debit")
        credits = sum(Decimal(row["amount"]) for row in lines if row["side"] == "credit")
        assert debits == credits


def test_notes_are_numbered_and_cross_referenced(client, engagement, preparer):
    body = client.get(f"/engagements/{engagement}/pack", headers=preparer).json()
    numbers = {note["number"] for note in body["notes"]}
    assert {1, 2, 3} <= numbers

    referenced = {
        line["note_number"]
        for statement in body["statements"]
        for section in statement["sections"]
        for line in section["lines"]
        if line["note_number"]
    }
    assert referenced <= numbers


def test_a_correction_keeps_the_original_read(client, engagement, preparer):
    response = client.post(
        f"/engagements/{engagement}/corrections",
        headers=preparer,
        json={"code": "1010", "value": "525000", "reason": "re-read from the scan"},
    )
    assert response.status_code == 200

    body = response.json()
    assert body["balance"] == "525000.00"
    assert body["unadjusted_balance"] == "520000.00"

    reverted = client.delete(f"/engagements/{engagement}/corrections/1010", headers=preparer)
    assert reverted.json()["balance"] == "520000.00"


def test_a_correction_requires_a_reason(client, engagement, preparer):
    response = client.post(
        f"/engagements/{engagement}/corrections",
        headers=preparer,
        json={"code": "1010", "value": "525000", "reason": ""},
    )
    assert response.status_code == 422


def test_the_audit_trail_names_who_did_what(client, engagement, preparer):
    events = client.get(f"/engagements/{engagement}/history", headers=preparer).json()
    actions = {event["action"] for event in events}
    assert {"engagement.created", "document.ingested", "balance.corrected"} <= actions
    assert all(event["actor_name"] for event in events)


def test_analytics_are_computed_from_the_compiled_pack(client, engagement, preparer):
    body = client.get(f"/engagements/{engagement}/analytics", headers=preparer).json()
    names = {ratio["name"] for ratio in body}
    assert {"Current ratio", "Gross margin"} <= names
    assert next(r for r in body if r["name"] == "Inventory turnover")["current"] is None


def test_the_exported_workbook_is_linked_not_flattened(client, engagement, preparer, tmp_path):
    response = client.get(f"/engagements/{engagement}/export", headers=preparer)
    assert response.status_code == 200

    path = tmp_path / "pack.xlsx"
    path.write_bytes(response.content)
    workbook = load_workbook(path)

    assert "Working TB" in workbook.sheetnames
    assert str(workbook["Working TB"]["F2"].value).startswith("=")
    assert "SUMIF" in str(workbook["Working TB"]["E2"].value)


# --- Authorisation -----------------------------------------------------------


def test_a_stranger_cannot_see_that_an_engagement_exists(client, engagement, outsider):
    # Not 403: confirming the id exists would leak the firm's client list.
    assert client.get(f"/engagements/{engagement}", headers=outsider).status_code == 404
    assert client.get(f"/engagements/{engagement}/pack", headers=outsider).status_code == 404


def test_the_engagement_list_is_scoped_to_membership(client, engagement, outsider, preparer):
    assert client.get("/engagements", headers=outsider).json() == []
    assert engagement in [row["id"] for row in client.get("/engagements", headers=preparer).json()]


def test_every_engagement_response_names_the_caller_role(client, engagement, preparer, partner):
    """`your_role` decides which controls the interface offers.

    It went missing on every one of these routes at once, and the symptom was
    not an error: the workspace simply greyed out uploading, mapping and
    correcting for the partner who owned the file, because the client read a
    null role as "no standing". Each route is asserted separately -- they build
    their principal by different paths, and only one of them was ever exercised
    by a test that looked at this field.
    """
    listed = client.get("/engagements", headers=preparer).json()
    assert [row["your_role"] for row in listed if row["id"] == engagement] == ["preparer"]

    read = client.get(f"/engagements/{engagement}", headers=preparer).json()
    assert read["your_role"] == "preparer"

    created = client.post(
        "/engagements",
        headers=partner,
        json={
            "client_name": "Role Echo Limited",
            "period_label": "FY2025",
            "period_start": "2024-07-01",
            "period_end": "2025-06-30",
        },
    ).json()
    # Whoever opens a file is its partner, and the response must say so --
    # otherwise the sign-off controls are hidden from them on the next screen.
    assert created["your_role"] == "partner"


def test_finalise_and_reopen_still_name_the_caller_role(client, engagement, partner, preparer):
    signed = client.post(f"/engagements/{engagement}/finalise", headers=partner)
    assert signed.status_code == 200
    assert signed.json()["your_role"] == "partner"

    reopened = client.post(
        f"/engagements/{engagement}/reopen",
        headers=partner,
        json={"reason": "the client sent a revised trial balance"},
    )
    assert reopened.status_code == 200
    assert reopened.json()["your_role"] == "partner"

    # And it is the *caller's* role, not the engagement's highest one.
    assert client.get(f"/engagements/{engagement}", headers=preparer).json()["your_role"] == (
        "preparer"
    )


def test_the_role_reported_is_never_borrowed_from_another_engagement(
    client, engagement, partner
):
    """A role is per engagement, so a second file must not inherit the first."""
    other = client.post(
        "/engagements",
        headers=partner,
        json={
            "client_name": "Separate Holdings Limited",
            "period_label": "FY2025",
            "period_start": "2024-07-01",
            "period_end": "2025-06-30",
        },
    ).json()["id"]

    listed = {row["id"]: row["your_role"] for row in client.get("/engagements", headers=partner).json()}
    assert listed[other] == "partner"
    assert engagement in listed


@pytest.mark.parametrize("value", ["nan", "NaN", "inf", "-Infinity", "1e999999", "abc", ""])
def test_a_correction_that_is_not_a_number_is_refused(client, engagement, preparer, value):
    """A stored NaN did not merely look odd -- it bricked the engagement.

    `Decimal("nan")` used to survive parsing and quantising untouched, so the
    balance was written as NaN. Every later read of that trial balance ran the
    parity check, `abs(total) <= tolerance` raised on the NaN, and the whole
    engagement answered 500 from then on. There was no way back through the
    interface, because the screen that would let someone correct the figure is
    the screen that would not load.
    """
    response = client.post(
        f"/engagements/{engagement}/corrections",
        headers=preparer,
        json={"code": "1010", "value": value, "reason": "probing the parser"},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "validation_failed"

    # And the engagement is still readable, which is the point.
    assert client.get(f"/engagements/{engagement}/trial-balance", headers=preparer).status_code == 200


@pytest.mark.parametrize(
    "control", [chr(0), chr(7), chr(27), chr(127)], ids=["nul", "bell", "escape", "del"]
)
def test_a_client_name_that_cannot_be_written_is_refused_at_creation(client, partner, control):
    """Refused where it enters, not where it breaks.

    These characters arrive by ordinary means -- a name pasted out of a PDF or
    a legacy system. `openpyxl` will not write them, so an engagement created
    with one reached the end of the work and then failed on export, every time,
    for good. The failure belongs at creation, in one sentence.
    """
    response = client.post(
        "/engagements",
        headers=partner,
        json={
            "client_name": f"Alpha{control}Limited",
            "period_label": "FY2025",
            "period_start": "2024-07-01",
            "period_end": "2025-06-30",
        },
    )
    assert response.status_code == 422
    assert "cannot be written" in response.json()["message"]


@pytest.mark.parametrize(
    "whitespace", [chr(9), chr(10), chr(11), chr(12)], ids=["tab", "newline", "vtab", "formfeed"]
)
def test_whitespace_in_a_client_name_is_tidied_rather_than_refused(client, partner, whitespace):
    """A character that can be safely normalised should be, not made an error."""
    response = client.post(
        "/engagements",
        headers=partner,
        json={
            "client_name": f"Alpha{whitespace}Limited",
            "period_label": "FY2025",
            "period_start": "2024-07-01",
            "period_end": "2025-06-30",
        },
    )
    assert response.status_code == 201
    assert response.json()["client_name"] == "Alpha Limited"


def test_an_awkward_client_name_still_exports(client, partner, csv_path):
    """The whole point of refusing above: the deliverable always builds."""
    created = client.post(
        "/engagements",
        headers=partner,
        json={
            "client_name": "Café  Réunion  (Pvt)	Ltd 🏭",
            "period_label": "FY2025",
            "period_start": "2024-07-01",
            "period_end": "2025-06-30",
        },
    )
    assert created.status_code == 201
    assert created.json()["client_name"] == "Café Réunion (Pvt) Ltd 🏭"
    identifier = created.json()["id"]

    with csv_path.open("rb") as handle:
        client.post(
            f"/engagements/{identifier}/documents",
            headers=partner,
            files={"file": (csv_path.name, handle, "text/csv")},
        )
    client.post(f"/engagements/{identifier}/classify", headers=partner, json={})

    exported = client.get(f"/engagements/{identifier}/export", headers=partner)
    assert exported.status_code == 200
    assert exported.content[:2] == b"PK"


@pytest.mark.parametrize(
    "method,suffix,payload",
    [
        ("post", "/classify", None),
        ("put", "/schedules", {"kind": "accruals", "rows": []}),
        ("post", "/corrections", {"code": "1010", "value": "1", "reason": "no"}),
    ],
)
def test_a_viewer_cannot_change_anything(client, engagement, viewer, method, suffix, payload):
    response = getattr(client, method)(
        f"/engagements/{engagement}{suffix}", headers=viewer, json=payload
    )
    assert response.status_code == 403
    assert response.json()["code"] == "not_permitted"


def test_a_viewer_can_read_and_export(client, engagement, viewer):
    assert client.get(f"/engagements/{engagement}/pack", headers=viewer).status_code == 200
    assert client.get(f"/engagements/{engagement}/export", headers=viewer).status_code == 200


def test_a_preparer_cannot_finalise(client, engagement, preparer):
    response = client.post(f"/engagements/{engagement}/finalise", headers=preparer)
    assert response.status_code == 403
    assert "partner" in response.json().get("detail", "")


def test_a_preparer_cannot_promote_themselves(client, engagement, preparer, preparer_id):
    response = client.put(
        f"/engagements/{engagement}/team",
        headers=preparer,
        json={"user_id": preparer_id, "role": "partner"},
    )
    assert response.status_code == 403


def test_an_administrator_is_not_automatically_on_an_engagement(client, engagement, administrator):
    # Managing the installation is not clearance to read a client file.
    assert client.get(f"/engagements/{engagement}", headers=administrator).status_code == 404
    assert client.get("/admin/users", headers=administrator).status_code == 200


def test_a_member_cannot_reach_the_admin_routes(client, partner):
    assert client.get("/admin/users", headers=partner).status_code == 403


# --- Input validation --------------------------------------------------------


@pytest.mark.parametrize(
    "start,end",
    [
        ("not-a-date", "2025-06-30"),
        ("2025-06-30", "2024-07-01"),
        ("2000-01-01", "2025-06-30"),
    ],
)
def test_an_impossible_period_is_refused(client, partner, start, end):
    response = client.post(
        "/engagements",
        headers=partner,
        json={
            "client_name": "Edge Case Limited",
            "period_label": "FY2025",
            "period_start": start,
            "period_end": end,
        },
    )
    assert response.status_code == 422


def test_a_blank_client_name_is_refused(client, partner):
    response = client.post(
        "/engagements",
        headers=partner,
        json={
            "client_name": "   ",
            "period_label": "FY2025",
            "period_start": "2024-07-01",
            "period_end": "2025-06-30",
        },
    )
    assert response.status_code == 422


def test_an_unknown_schedule_kind_is_refused(client, engagement, preparer):
    response = client.put(
        f"/engagements/{engagement}/schedules",
        headers=preparer,
        json={"kind": "invented", "rows": []},
    )
    assert response.status_code == 422


def test_an_impossible_asset_row_is_refused_naming_the_row(client, engagement, preparer):
    response = client.put(
        f"/engagements/{engagement}/schedules",
        headers=preparer,
        json={
            "kind": "fixed_assets",
            "rows": [FIXED_ASSETS[0], {**FIXED_ASSETS[1], "rate": "500"}],
        },
    )
    assert response.status_code == 422
    assert "row 2" in response.json()["message"]


def test_an_executable_disguised_as_a_csv_is_refused(client, engagement, preparer):
    response = client.post(
        f"/engagements/{engagement}/documents",
        headers=preparer,
        files={"file": ("ledger.csv", b"MZ\x90\x00" + b"\x00" * 64, "text/csv")},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "document_rejected"


def test_an_unknown_engagement_is_a_404(client, partner):
    assert client.get("/engagements/does-not-exist/pack", headers=partner).status_code == 404


def test_a_write_is_durable_before_it_is_acknowledged(client, partner):
    """A created engagement must be visible to a connection opened afterwards.

    FastAPI tears dependencies down after the response is sent, so committing
    there acknowledges a write before it lands and the next request can 404 on
    a row the client has already been told exists.
    """
    from ledgeriq.db import Engagement, session_scope

    created = client.post(
        "/engagements",
        headers=partner,
        json={
            "client_name": "Durability Test Limited",
            "period_label": "FY2025",
            "period_start": "2024-07-01",
            "period_end": "2025-06-30",
        },
    ).json()

    with session_scope() as fresh:
        assert fresh.get(Engagement, created["id"]) is not None


# --- Finalisation (last: it changes the shared engagement) --------------------


def test_zz_finalising_locks_the_figures(client, engagement, partner, preparer):
    assert client.post(f"/engagements/{engagement}/finalise", headers=partner).status_code == 200

    blocked = client.post(
        f"/engagements/{engagement}/corrections",
        headers=preparer,
        json={"code": "1010", "value": "999", "reason": "should not be allowed"},
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "engagement_finalised"


def test_zz_a_finalised_engagement_is_still_readable(client, engagement, viewer):
    assert client.get(f"/engagements/{engagement}/pack", headers=viewer).status_code == 200
    assert client.get(f"/engagements/{engagement}/export", headers=viewer).status_code == 200


def test_zz_finalising_twice_is_refused(client, engagement, partner):
    assert client.post(f"/engagements/{engagement}/finalise", headers=partner).status_code == 409


def test_zz_reopening_requires_a_reason_and_is_recorded(client, engagement, partner, preparer):
    assert (
        client.post(
            f"/engagements/{engagement}/reopen", headers=partner, json={"reason": ""}
        ).status_code
        == 422
    )

    response = client.post(
        f"/engagements/{engagement}/reopen",
        headers=partner,
        json={"reason": "the client sent a revised trial balance"},
    )
    assert response.status_code == 200
    assert response.json()["is_finalised"] is False

    events = client.get(f"/engagements/{engagement}/history", headers=preparer).json()
    assert any(event["action"] == "engagement.reopened" for event in events)

    # And work is possible again.
    assert (
        client.post(
            f"/engagements/{engagement}/corrections",
            headers=preparer,
            json={"code": "1010", "value": "520000", "reason": "unchanged"},
        ).status_code
        == 200
    )


# --- Sessions ----------------------------------------------------------------


def test_signing_out_ends_the_session(client):
    make_user("temporary@firm.pk")
    headers = sign_in(client, "temporary@firm.pk")

    assert client.get("/whoami", headers=headers).status_code == 200
    assert client.post("/auth/sign-out", headers=headers).status_code == 204

    # A fresh client, so the shared one's cookie cannot mask the revocation.
    with TestClient(app) as fresh:
        assert fresh.get("/whoami", headers=headers).status_code == 401


def test_changing_a_password_requires_the_current_one(client, partner):
    response = client.post(
        "/auth/password",
        headers=partner,
        json={"current_password": "wrong", "new_password": "another-fine-passphrase"},
    )
    assert response.status_code == 401


def test_a_weak_new_password_is_refused_with_a_reason(client):
    make_user("weakling@firm.pk")
    headers = sign_in(client, "weakling@firm.pk")

    response = client.post(
        "/auth/password",
        headers=headers,
        json={"current_password": PASSWORD, "new_password": "password123"},
    )
    assert response.status_code == 422
    assert "breach" in response.json()["message"]


def test_choosing_another_sheet_discards_the_work_done_on_the_first(
    client, engagement, preparer, tmp_path
):
    """The cost of the sheet picker, stated in a test rather than discovered.

    Re-reading is wholesale by design -- an account that has gone from the
    client's export has genuinely gone, and carrying it forward would reinstate
    a balance they removed. That is right, and it means every correction and
    every hand-set reporting line on the previous chart is deleted.

    Before the picker, changing sheets meant deliberately uploading the file
    again. Now it is one click in a list, so the interface has to say what it
    is about to throw away. This pins the behaviour the warning is warning
    about; if re-reading ever starts preserving corrections, this test should
    fail and the warning should go.
    """
    from openpyxl import Workbook

    book = Workbook()
    book.remove(book.active)
    for title, seed in (("First", 1), ("Second", 2)):
        sheet = book.create_sheet(title=title)
        sheet.append(("Particulars", "Debit", "Credit"))
        for n in range(4):
            sheet.append((f"{title} account {n}", 100 * seed, None))
        for n in range(4):
            sheet.append((f"{title} equity {n}", None, 100 * seed))
    path = tmp_path / "two.xlsx"
    book.save(path)

    def upload(sheet: str | None = None):
        with path.open("rb") as handle:
            return client.post(
                f"/engagements/{engagement}/documents",
                headers=preparer,
                files={"file": ("two.xlsx", handle, "application/vnd.ms-excel")},
                data={"sheet": sheet} if sheet else {},
            )

    first = upload()
    assert first.status_code == 200, first.text
    assert len(first.json()["candidates"]) == 2

    # Do some work on it: correct a figure.
    chart = client.get(f"/engagements/{engagement}/trial-balance", headers=preparer).json()
    code = chart["accounts"][0]["code"]
    corrected = client.post(
        f"/engagements/{engagement}/corrections",
        headers=preparer,
        json={"code": code, "value": "12345.00", "reason": "agreed to the ledger"},
    )
    assert corrected.status_code == 200, corrected.text

    after = client.get(f"/engagements/{engagement}/trial-balance", headers=preparer).json()
    assert any(row["balance"] != row["unadjusted_balance"] for row in after["accounts"])

    # Now switch sheets. The correction does not survive, and neither does the
    # account it was made against.
    assert upload("Second").status_code == 200
    switched = client.get(f"/engagements/{engagement}/trial-balance", headers=preparer).json()

    assert all(row["balance"] == row["unadjusted_balance"] for row in switched["accounts"])
    assert all(not row["name"].startswith("First") for row in switched["accounts"])
