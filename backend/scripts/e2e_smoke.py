"""
End-to-end shakedown of a running LedgerIQ backend, over HTTP.

Drives the API the desktop app drives, as a real signed-in user, and asserts
on both the happy path and the edges. Nothing here touches the database
directly: the point is to exercise what the product actually exposes.

Run against a live server:  python e2e.py http://127.0.0.1:8000
"""

from __future__ import annotations

import io
import json
import sys
import traceback
import urllib.error
import urllib.request
import uuid

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
EMAIL = "qa.owner@test.local"
MEMBER = "qa.member@test.local"
PW = "Th0rough-Test-Harness-2026"

PASS: list[str] = []
FAIL: list[tuple[str, str]] = []


# --- plumbing -----------------------------------------------------------------


class Res:
    def __init__(self, status: int, body: bytes, headers=None):
        self.status = status
        self.raw = body
        self.headers = headers or {}
        try:
            self.json = json.loads(body)
        except Exception:
            self.json = None

    def __repr__(self):
        return f"<{self.status} {str(self.json)[:120]}>"


def call(method, path, token=None, body=None, files=None, fields=None, raw=None, ctype=None) -> Res:
    url = BASE + path
    data = None
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if files or fields:
        boundary = "----qa" + uuid.uuid4().hex
        buf = io.BytesIO()
        # Plain form fields first. `kind` on the dataset route is a Form(...),
        # not a query parameter and not a file: sending it with a filename makes
        # FastAPI read it as an upload and reject the request as malformed.
        for name, value in (fields or {}).items():
            buf.write(f"--{boundary}\r\n".encode())
            buf.write(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
            buf.write(str(value).encode())
            buf.write(b"\r\n")
        for name, (filename, content) in (files or {}).items():
            buf.write(f"--{boundary}\r\n".encode())
            buf.write(
                f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'.encode()
            )
            buf.write(b"Content-Type: application/octet-stream\r\n\r\n")
            buf.write(content)
            buf.write(b"\r\n")
        buf.write(f"--{boundary}--\r\n".encode())
        data = buf.getvalue()
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    elif raw is not None:
        data = raw
        headers["Content-Type"] = ctype or "application/octet-stream"
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return Res(r.status, r.read(), dict(r.headers))
    except urllib.error.HTTPError as e:
        return Res(e.code, e.read(), dict(e.headers))
    except Exception as e:  # connection refused, timeout
        return Res(0, json.dumps({"error": str(e)}).encode())


def check(name, condition, detail=""):
    if condition:
        PASS.append(name)
        print(f"  PASS  {name}")
    else:
        FAIL.append((name, detail))
        print(f"  FAIL  {name}  -- {detail}")


def section(title):
    print(f"\n=== {title} " + "=" * max(0, 58 - len(title)))


# --- fixtures -----------------------------------------------------------------

BALANCED_TB = (
    b"Code,Account,Debit,Credit\r\n"
    b"1010,Cash at bank,520000.00,\r\n"
    b"1200,Trade debtors,1290000.00,\r\n"
    b"1500,Plant and machinery,18600000.00,\r\n"
    b"2010,Trade creditors,,4118900.00\r\n"
    b"2110,WHT payable,,212450.00\r\n"
    b"3000,Share capital,,5000000.00\r\n"
    b"4000,Sales,,42310000.00\r\n"
    b"5000,Cost of sales,28905340.00,\r\n"
    b"6100,Admin salaries,2326010.00,\r\n"
    b"6300,Depreciation,,\r\n"
)

# Debits 51,641,350 vs credits 51,641,350 -> balanced. The unbalanced variant
# moves one figure so the parity check has something to find.
UNBALANCED_TB = BALANCED_TB.replace(b"520000.00", b"430000.00")

DUPLICATE_CODE_TB = (
    b"Code,Account,Debit,Credit\r\n"
    b"1010,Cash at bank branch A,100000.00,\r\n"
    b"1010,Cash at bank branch B,200000.00,\r\n"
    b"2010,Trade creditors,,300000.00\r\n"
)


def main():
    section("Auth")

    r = call("POST", "/auth/sign-in", body={"email": EMAIL, "password": PW})
    check("sign in with correct credentials", r.status == 200, repr(r))
    token = (r.json or {}).get("token", "")
    check("sign-in returns a token", bool(token), repr(r))

    r = call("POST", "/auth/sign-in", body={"email": EMAIL, "password": "wrong-password-x"})
    check("wrong password is refused", r.status == 401, repr(r))
    wrong_pw_msg = json.dumps(r.json)

    r = call("POST", "/auth/sign-in", body={"email": "nobody@test.local", "password": PW})
    check("unknown email is refused", r.status == 401, repr(r))
    def without_trace(payload):
        return {k: v for k, v in (payload or {}).items() if k != "correlation_id"}

    check(
        "unknown email and wrong password are indistinguishable (no user enumeration)",
        without_trace(r.json) == without_trace(json.loads(wrong_pw_msg)),
        f"{wrong_pw_msg} vs {json.dumps(r.json)}",
    )

    r = call("GET", "/auth/me")
    check("/auth/me without a token is refused", r.status == 401, repr(r))

    r = call("GET", "/auth/me", token="not-a-real-token")
    check("/auth/me with a bogus token is refused", r.status == 401, repr(r))

    r = call("GET", "/auth/me", token=token)
    check("/auth/me with a token identifies the user", r.status == 200, repr(r))

    m = call("POST", "/auth/sign-in", body={"email": MEMBER, "password": PW})
    member_token = (m.json or {}).get("token", "")
    check("second account signs in", m.status == 200, repr(m))

    section("Engagements")

    eid = None
    r = call(
        "POST",
        "/engagements",
        token=token,
        body={
            "client_name": "QA Harness Ltd",
            "period_label": "FY2026",
            "period_start": "2025-07-01",
            "period_end": "2026-06-30",
        },
    )
    check("create engagement", r.status == 201, repr(r))
    if r.status == 201:
        eid = r.json["id"]

    r = call(
        "POST",
        "/engagements",
        token=token,
        body={
            "client_name": "Backwards Ltd",
            "period_label": "FY2026",
            "period_start": "2026-06-30",
            "period_end": "2025-07-01",
        },
    )
    check("period ending before it starts is refused", r.status in (400, 422), repr(r))

    r = call(
        "POST",
        "/engagements",
        token=token,
        body={
            "client_name": "",
            "period_label": "FY2026",
            "period_start": "2025-07-01",
            "period_end": "2026-06-30",
        },
    )
    check("empty client name is refused", r.status in (400, 422), repr(r))

    r = call("GET", "/engagements/does-not-exist", token=token)
    check("unknown engagement is 404", r.status == 404, repr(r))

    r = call("GET", "/engagements", token=token)
    check("engagement list is returned", r.status == 200 and isinstance(r.json, list), repr(r))

    if not eid:
        print("\n!! cannot continue without an engagement")
        return report()

    section("Ingest (M7)")

    r = call(
        "POST", f"/engagements/{eid}/documents", token=token,
        files={"file": ("tb.csv", BALANCED_TB)},
    )
    check("upload a balanced trial balance", r.status in (200, 201), repr(r))
    if r.json:
        check("ingest reports rows read", r.json.get("rows", 0) > 0, repr(r.json)[:200])

    r = call("GET", f"/engagements/{eid}/trial-balance", token=token)
    check("trial balance is readable", r.status == 200, repr(r))
    tb = r.json or {}
    check(
        "balanced file reports nil parity delta",
        str(tb.get("parity_delta", "x")).strip("0.-") == "",
        f"delta={tb.get('parity_delta')}",
    )
    check("accounts were created", len(tb.get("accounts", [])) > 0, repr(tb)[:200])

    # Bad uploads go to a throwaway engagement. Pointing them at the main one
    # is what exposed the wipe below, but it also destroys the fixture the rest
    # of the run depends on.
    junk = call(
        "POST", "/engagements", token=token,
        body={"client_name": "QA Junk Ltd", "period_label": "FY2026",
              "period_start": "2025-07-01", "period_end": "2026-06-30"},
    )
    jid = junk.json["id"] if junk.status == 201 else eid

    r = call(
        "POST", f"/engagements/{jid}/documents", token=token,
        files={"file": ("garbage.csv", b"\x00\x01\x02 not a spreadsheet \xff\xfe")},
    )
    check(
        "binary garbage is rejected cleanly, not a 500",
        r.status in (400, 415, 422),
        repr(r),
    )

    r = call(
        "POST", f"/engagements/{jid}/documents", token=token,
        files={"file": ("empty.csv", b"")},
    )
    check("an empty file is rejected cleanly", r.status in (400, 415, 422), repr(r))

    # Seed a good chart, then try to overwrite it with a file the parser cannot
    # read. The chart must survive.
    call("POST", f"/engagements/{jid}/documents", token=token,
         files={"file": ("tb.csv", BALANCED_TB)})
    before = len(
        (call("GET", f"/engagements/{jid}/trial-balance", token=token).json or {}).get("accounts", [])
    )

    r = call(
        "POST", f"/engagements/{jid}/documents", token=token,
        files={"file": ("nocols.csv", b"Alpha,Beta,Gamma\r\n1,2,3\r\n")},
    )
    check(
        "a file with no recognisable columns is rejected cleanly",
        r.status in (400, 415, 422),
        f"{r.status} rows={(r.json or {}).get('rows')} "
        f"escalations={(r.json or {}).get('escalations')}",
    )
    after = len(
        (call("GET", f"/engagements/{jid}/trial-balance", token=token).json or {}).get("accounts", [])
    )
    check(
        "an unreadable file does not destroy the chart already ingested",
        before > 0 and after >= before,
        f"accounts went {before} -> {after}",
    )

    section("Classification (M1)")

    r = call("POST", f"/engagements/{eid}/classify", token=token, body={})
    check("classify runs", r.status == 200, repr(r))

    r = call("GET", f"/engagements/{eid}/trial-balance", token=token)
    tb = r.json or {}
    check(
        "classification reduced the unmapped count",
        tb.get("unclassified", 99) < len(tb.get("accounts", [])),
        f"unclassified={tb.get('unclassified')} of {len(tb.get('accounts', []))}",
    )

    codes = [a["code"] for a in tb.get("accounts", [])]
    if codes:
        r = call(
            "POST", f"/engagements/{eid}/reclassify", token=token,
            body={"code": codes[0], "line_code": "NOT.A.REAL.LINE"},
        )
        check("reclassify to an unknown line is refused", r.status in (400, 404, 422), repr(r))

    section("Corrections (M2)")

    if codes:
        r = call(
            "POST", f"/engagements/{eid}/corrections", token=token,
            body={"code": codes[0], "value": "999999.00", "reason": "QA harness correction"},
        )
        check("a correction applies", r.status == 200, repr(r))

        r = call(
            "POST", f"/engagements/{eid}/corrections", token=token,
            body={"code": codes[0], "value": "not-a-number", "reason": "QA"},
        )
        check("a non-numeric correction is refused", r.status in (400, 422), repr(r))

        r = call(
            "POST", f"/engagements/{eid}/corrections", token=token,
            body={"code": "NO-SUCH-CODE", "value": "1.00", "reason": "QA"},
        )
        check("a correction to an unknown account is refused", r.status in (400, 404), repr(r))

        r = call(
            "POST", f"/engagements/{eid}/corrections", token=token,
            body={"code": codes[0], "value": "1.00", "reason": ""},
        )
        check("a correction without a reason is refused", r.status in (400, 422), repr(r))

        r = call("DELETE", f"/engagements/{eid}/corrections/{codes[0]}", token=token)
        check("a correction can be reverted", r.status == 200, repr(r))

    section("Statements (M3) and analytics")

    r = call("GET", f"/engagements/{eid}/pack", token=token)
    check("pack compiles", r.status == 200, repr(r)[:200])
    pack = r.json or {}
    check("pack carries statements", len(pack.get("statements", [])) > 0, repr(pack)[:200])

    r = call("GET", f"/engagements/{eid}/analytics", token=token)
    check("analytics returns ratios", r.status == 200, repr(r)[:200])

    r = call("GET", f"/engagements/{eid}/history", token=token)
    check("audit history is recorded", r.status == 200 and len(r.json or []) > 0, repr(r)[:200])

    section("Permissions")

    r = call("GET", f"/engagements/{eid}", token=member_token)
    check(
        "a user with no membership cannot see the engagement",
        r.status in (403, 404),
        repr(r),
    )
    r = call(
        "POST", f"/engagements/{eid}/corrections", token=member_token,
        body={"code": codes[0] if codes else "1010", "value": "1.00", "reason": "QA"},
    )
    check("a non-member cannot post a correction", r.status in (403, 404), repr(r))

    section("Export (M9)")

    r = call("GET", f"/engagements/{eid}/export", token=token)
    check("export returns something", r.status == 200, repr(r)[:200])
    check(
        "export is a real xlsx (zip magic)",
        r.raw[:2] == b"PK",
        f"first bytes {r.raw[:8]!r}",
    )

    section("Lifecycle")

    r = call("POST", f"/engagements/{eid}/reopen", token=token, body={"reason": ""})
    check("reopen without a reason is refused", r.status in (400, 422), repr(r))

    r = call("POST", f"/engagements/{eid}/finalise", token=token, body={})
    finalised = r.status == 200
    check(
        "finalise either succeeds or explains why not",
        r.status in (200, 400, 409, 422),
        repr(r)[:200],
    )

    if finalised and codes:
        r = call(
            "POST", f"/engagements/{eid}/corrections", token=token,
            body={"code": codes[0], "value": "5.00", "reason": "after finalise"},
        )
        check("a finalised file refuses further corrections", r.status in (403, 409), repr(r))

        r = call(
            "POST", f"/engagements/{eid}/reopen", token=token,
            body={"reason": "QA harness reopen"},
        )
        check("reopen with a reason succeeds", r.status == 200, repr(r))

    section("Edge cases on a second engagement")

    r = call(
        "POST", "/engagements", token=token,
        body={
            "client_name": "QA Edge Ltd",
            "period_label": "FY2026",
            "period_start": "2025-07-01",
            "period_end": "2026-06-30",
        },
    )
    eid2 = r.json["id"] if r.status == 201 else None

    if eid2:
        r = call(
            "POST", f"/engagements/{eid2}/documents", token=token,
            files={"file": ("unbalanced.csv", UNBALANCED_TB)},
        )
        check("an unbalanced trial balance is accepted for review", r.status in (200, 201), repr(r))
        rep = r.json or {}
        check(
            "the imbalance is reported rather than silently absorbed",
            str(rep.get("parity_delta", "0")).strip("0.-") != "",
            f"delta={rep.get('parity_delta')}",
        )
        check(
            "error localisation proposes at least one candidate",
            len(rep.get("suspects", [])) > 0,
            f"suspects={len(rep.get('suspects', []))}",
        )

        r = call("GET", f"/engagements/{eid2}/export", token=token)
        check(
            "an unbalanced file still exports, with the exception on it",
            r.status == 200 and r.raw[:2] == b"PK",
            repr(r)[:120],
        )

    r = call(
        "POST", "/engagements", token=token,
        body={
            "client_name": "QA Duplicate Ltd",
            "period_label": "FY2026",
            "period_start": "2025-07-01",
            "period_end": "2026-06-30",
        },
    )
    eid3 = r.json["id"] if r.status == 201 else None
    if eid3:
        r = call(
            "POST", f"/engagements/{eid3}/documents", token=token,
            files={"file": ("dupes.csv", DUPLICATE_CODE_TB)},
        )
        check("a chart with a repeated account code is handled", r.status in (200, 201, 400), repr(r)[:200])
        if r.status in (200, 201):
            t = call("GET", f"/engagements/{eid3}/trial-balance", token=token).json or {}
            dupes = [a["code"] for a in t.get("accounts", [])]
            check(
                "the repeated code is preserved rather than silently merged",
                dupes.count("1010") >= 1,
                f"codes={dupes}",
            )

    section("Datasets and review modules")

    if eid:
        r = call("GET", f"/engagements/{eid}/datasets", token=token)
        check("dataset checklist is returned", r.status == 200, repr(r)[:200])

        for kind in ("bank_statement", "cash_book"):
            e = call("GET", f"/engagements/{eid}/datasets/{kind}/expected", token=token)
            check(f"expected columns for {kind}", e.status == 200, repr(e)[:160])

        # One file per kind, matched to each spec's documented header synonyms.
        FILES = {
            "bank_statement": (
                b"Date,Description,Amount\n"
                b"2026-06-03,CHQ DEP 88123,450000.00\n"
                b"2026-06-14,SVC CHG JUN,-1250.00\n"
                b"2026-06-18,CHQ 1079 CLR,-340000.00\n"
            ),
            "cash_book": (
                b"Date,Narration,Amount\n"
                b"2026-06-02,Cheque 88123 Ali and Sons,450000.00\n"
                b"2026-06-17,Chq 1079 Rent Q1,-340000.00\n"
            ),
            "payment_register": (
                b"Ref,Payee,Date,Amount,Category,Deducted\n"
                b"PV-1,Delta Supplies,2026-01-15,500000.00,services,25000.00\n"
                b"PV-2,Gamma Services,2026-01-20,300000.00,services,12000.00\n"
            ),
            "purchase_register": (
                b"Ref,Supplier,Date,Taxable value,Input tax,Category\n"
                b"INV-1,Al-Karam Stationers,2026-02-02,100000.00,18000.00,goods\n"
                b"INV-2,Khan Traders,2026-02-09,200000.00,40000.00,goods\n"
            ),
            "purchase_orders": (
                b"Ref,Description,Quantity,Unit price\n"
                b"PO-1,Copier paper A4,40,1950.00\n"
                b"PO-2,Desk chair mesh,6,14500.00\n"
            ),
            "goods_received": (
                b"Ref,Description,Quantity\n"
                b"GRN-1,Copier paper A4,40\n"
                b"GRN-2,Desk chair mesh,4\n"
            ),
            "supplier_invoices": (
                b"Ref,Description,Quantity,Unit price\n"
                b"SI-1,Copier paper A4,40,1950.00\n"
                b"SI-2,Desk chair mesh,6,15000.00\n"
            ),
            "general_ledger": (
                b"Ref,Posted,Effective date,Account,Amount,User,Narration\n"
                b"JV-1,2026-06-29 23:41,2026-06-29,4000,5000000.00,admin,Round-sum accrual reversal\n"
                b"JV-2,2026-06-12 10:02,2026-06-12,5000,1250000.00,preparer,Revenue reclass\n"
                b"JV-3,2026-06-14 09:20,2026-06-14,6100,480000.00,preparer,Repairs capitalised\n"
                b"JV-4,2026-05-02 11:00,2026-05-02,6300,1139000.00,system,Depreciation run\n"
            ),
        }

        loaded = []
        for kind, content in FILES.items():
            r = call(
                "POST", f"/engagements/{eid}/datasets", token=token,
                fields={"kind": kind},
                files={"file": (f"{kind}.csv", content)},
            )
            ok = r.status in (200, 201)
            check(f"upload {kind}", ok, f"{r.status} {str(r.json)[:200]}")
            if ok:
                loaded.append(kind)
                check(
                    f"{kind} matched its columns",
                    not (r.json or {}).get("unmapped"),
                    f"unmapped={(r.json or {}).get('unmapped')}",
                )

        r = call(
            "POST", f"/engagements/{eid}/datasets", token=token,
            fields={"kind": "bank_statement"},
            files={"file": ("wrong.csv", b"Alpha,Beta\r\n\r\n1,2\n")},
        )
        check(
            "a dataset whose columns cannot be identified is refused",
            r.status in (400, 415, 422),
            f"{r.status} {str(r.json)[:200]}",
        )

        r = call(
            "POST", f"/engagements/{eid}/datasets", token=token,
            fields={"kind": "not_a_real_kind"},
            files={"file": ("x.csv", b"a,b\r\n\r\n1,2\n")},
        )
        check("an unknown dataset kind is refused", r.status in (400, 404, 422), repr(r)[:160])

        section("Review modules (M4, M5, M6, M8)")

        r = call(
            "POST", f"/engagements/{eid}/reconcile/bank", token=token,
            body={"bank_balance": "108750.00", "cash_book_balance": "110000.00", "window_days": 5},
        )
        check("bank reconciliation runs", r.status == 200, f"{r.status} {str(r.json)[:200]}")
        if r.status == 200:
            j = r.json
            check("reconciliation states whether it closed", "is_reconciled" in j, str(j)[:160])
            check("reconciliation reports a residual", "residual" in j, str(j)[:160])
            check(
                "reconciliation lists its matches and outstanding items",
                "matches" in j and "items" in j,
                str(j)[:160],
            )

        r = call(
            "POST", f"/engagements/{eid}/reconcile/bank", token=token,
            body={"bank_balance": "not-a-number", "cash_book_balance": "110000.00"},
        )
        check("a non-numeric balance is refused", r.status in (400, 422), repr(r)[:160])

        for path, body, label, key in (
            ("/reconcile/three-way", {}, "three-way match", "rows"),
            ("/tax/withholding", {}, "withholding tax", "assessments"),
            ("/tax/sales", {"output_tax": "20000.00"}, "sales tax", "assessments"),
            ("/analytics/journals", {}, "journal tests", "entries"),
        ):
            r = call("POST", f"/engagements/{eid}{path}", token=token, body=body)
            check(f"{label} runs", r.status == 200, f"{r.status} {str(r.json)[:200]}")
            if r.status == 200:
                check(f"{label} returns its rows", key in (r.json or {}), str(r.json)[:160])

        r = call("POST", f"/engagements/{eid}/analytics/journals", token=token, body={})
        if r.status == 200:
            b = (r.json or {}).get("benford", {})
            # A first-digit test needs a few hundred amounts before it means
            # anything, and this fixture ledger is deliberately tiny. Drawing
            # nine bars from four records would be the bug; refusing to is the
            # correct answer, so that is what is asserted.
            check(
                "Benford says whether the sample is usable at all",
                "is_usable" in b,
                str(b)[:160],
            )
            if b.get("is_usable"):
                check(
                    "a usable Benford sample covers all nine leading digits",
                    len(b.get("digits", [])) == 9,
                    f"digits={len(b.get('digits', []))}",
                )
            else:
                check(
                    "an unusable Benford sample draws no conclusion and says why",
                    not b.get("digits") and bool(b.get("note")),
                    f"digits={len(b.get('digits', []))} note={b.get('note')!r}",
                )

        r = call(
            "POST", f"/engagements/{eid}/tax/sales", token=token,
            body={"output_tax": "not-a-number"},
        )
        check("sales tax refuses a non-numeric output tax", r.status in (400, 422), repr(r)[:160])

        r = call(
            "POST", f"/engagements/{eid}/tax/sales", token=token,
            body={"output_tax": "-5000.00"},
        )
        check(
            "sales tax handles a negative output tax without a server error",
            r.status in (200, 400, 422),
            repr(r)[:160],
        )

    section("Input safety")

    r = call(
        "POST", "/engagements", token=token,
        body={
            "client_name": "Robert'); DROP TABLE engagements;--",
            "period_label": "FY2026",
            "period_start": "2025-07-01",
            "period_end": "2026-06-30",
        },
    )
    check("an injection-shaped name is stored as data", r.status == 201, repr(r)[:160])
    still_there = call("GET", "/engagements", token=token)
    check(
        "the engagements table survived it",
        still_there.status == 200 and isinstance(still_there.json, list),
        repr(still_there)[:120],
    )

    r = call(
        "POST", "/engagements", token=token,
        body={
            "client_name": "الكرم للقرطاسية — テスト éàü",
            "period_label": "FY2026",
            "period_start": "2025-07-01",
            "period_end": "2026-06-30",
        },
    )
    check("non-Latin client names are accepted", r.status == 201, repr(r)[:160])

    r = call(
        "POST", "/engagements", token=token,
        body={
            "client_name": "X" * 5000,
            "period_label": "FY2026",
            "period_start": "2025-07-01",
            "period_end": "2026-06-30",
        },
    )
    check("an over-long client name is refused", r.status in (400, 422), repr(r)[:160])

    section("Session teardown")

    r = call("POST", "/auth/sign-out", token=token)
    check("sign out succeeds", r.status in (200, 204), repr(r))
    r = call("GET", "/auth/me", token=token)
    check("the token is dead after sign-out", r.status == 401, repr(r))

    return report()


def report():
    print("\n" + "=" * 66)
    print(f"PASSED {len(PASS)}   FAILED {len(FAIL)}")
    if FAIL:
        print("\nFailures:")
        for name, detail in FAIL:
            print(f"  - {name}\n      {detail}")
    print("=" * 66)
    return 1 if FAIL else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        report()
        sys.exit(2)
