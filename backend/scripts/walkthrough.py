"""Drive the whole product through HTTP exactly as the desktop app does.

A smoke test for a built installation: signs in, changes the bootstrap
password, compiles a statement pack, runs all four review modules, signs the
file off, and proves the sign-off actually locks the figures.

    python -m ledgeriq serve            # in one terminal
    python scripts/walkthrough.py       # in another
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import random
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta

TOKEN = ""


def call(base, path, payload=None, method=None):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"

    request = urllib.request.Request(
        base + path,
        data=data,
        method=method or ("POST" if data is not None else "GET"),
        headers=headers,
    )
    with urllib.request.urlopen(request) as response:
        body = response.read()
    return json.loads(body) if body else None


def upload(base, path, fields, filename, rows):
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\r\n").writerows(rows)

    boundary = "----ledgeriq-walkthrough"
    parts = b""
    for key, value in fields.items():
        parts += (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'
        ).encode()
    parts += (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
        f'filename="{filename}"\r\nContent-Type: text/csv\r\n\r\n'
    ).encode()
    parts += buffer.getvalue().encode() + f"\r\n--{boundary}--\r\n".encode()

    request = urllib.request.Request(
        base + path,
        data=parts,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Authorization": f"Bearer {TOKEN}",
        },
    )
    with urllib.request.urlopen(request) as response:
        return json.loads(response.read())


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

BANK = [
    ["Sr.", "TRANSACTION DATE", "Particulars", "Deposit", "Withdrawal"],
    ["BK-1", "23/06/2025", "CHQ 88123 CLG", "", "125,000.00"],
    ["BK-2", "30/06/2025", "FT-IBFT-00291 INWARD", "310,000.00", ""],
    ["BK-3", "28/06/2025", "CASH DEP CONSOLIDATED", "100,000.00", ""],
    ["BK-4", "30/06/2025", "SERVICE CHARGES JUN", "", "1,450.00"],
    ["BK-5", "30/06/2025", "PROFIT ON DEPOSIT", "18,000.00", ""],
]

CASH_BOOK = [
    ["Voucher", "Date", "Narration", "Receipt", "Payment"],
    ["CB-1", "20/06/2025", "Cheque 88123 to Alpha Traders", "", "125,000.00"],
    ["CB-2", "26/06/2025", "Cheque 88124 to Delta Supplies", "", "48,000.00"],
    ["CB-3", "28/06/2025", "Receipt from Beta Mills", "310,000.00", ""],
    ["CB-4", "29/06/2025", "Cheque 88125 salaries", "", "92,000.00"],
    ["CB-5", "27/06/2025", "Cash sales deposit", "60,000.00", ""],
    ["CB-6", "27/06/2025", "Cash sales deposit branch", "40,000.00", ""],
]

PROCUREMENT = {
    "purchase_orders": [
        ["Line", "Item", "Qty", "UOM", "Rate"],
        ["PO-1", "M8 Hex Bolts Zinc Plated", "100", "carton", "2400"],
        ["PO-2", "Rubber Gasket 50mm", "40", "box", "1800"],
        ["PO-3", "Steel Washers M8", "20", "carton", "960"],
    ],
    "goods_received": [
        ["Line", "Item", "Qty", "UOM"],
        ["GRN-1", "M8 Hex Bolts", "60", "carton"],
        ["GRN-2", "Rubber Gaskets 50 mm", "40", "box"],
    ],
    "supplier_invoices": [
        ["Line", "Item", "Qty", "UOM", "Rate"],
        ["INV-1", "M8 Hex Bolts Zinc", "1440", "piece", "100"],
        ["INV-2", "Rubber Gasket 50mm", "40", "box", "1980"],
        ["INV-3", "Delivery charges", "1", "each", "3500"],
    ],
}

PAYMENTS = [
    ["Voucher", "Date", "Vendor", "NTN", "Gross", "Nature", "Tax Deducted", "Company", "Filer"],
    ["PV-1", "15/01/2025", "Delta Supplies", "1234567-8", "500000", "goods", "25000", "yes", "yes"],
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
    ["PV-3", "25/01/2025", "Omega Traders", "3456789-0", "200000", "goods", "0", "no", "no"],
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


def general_ledger() -> list[list[str]]:
    """Four hundred ordinary postings and one that trips every rule."""
    rng = random.Random(11)
    rows = [["Journal", "Posted", "Date", "Account", "Debit", "Credit", "Posted By", "Narration"]]
    for index in range(400):
        day = date(2025, 3, 1) + timedelta(days=rng.randint(0, 20))
        posted = datetime.combine(day, datetime.min.time().replace(hour=rng.randint(9, 17)))
        rows.append(
            [
                f"JV-{index}",
                posted.isoformat(timespec="minutes"),
                day.strftime("%d/%m/%Y"),
                "6010",
                f"{round(10 ** rng.uniform(3, 6), 2)}",
                "",
                "accounts.clerk",
                "Routine posting",
            ]
        )
    rows.append(
        ["JV-ODD", "2025-06-29T03:05", "30/06/2025", "3020", "2500000", "", "finance.director", ""]
    )
    return rows


def main() -> int:
    global TOKEN

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True, help="the bootstrap one-time password")
    parser.add_argument("--new-password", default="a-far-better-passphrase-2025")
    args = parser.parse_args()
    base = args.base

    try:
        health = call(base, "/health")
    except urllib.error.URLError:
        print(f"No backend at {base}. Start it with: python -m ledgeriq serve", file=sys.stderr)
        return 1
    print(f"LedgerIQ {health['version']} — licensed: {health['licensed']}")

    issued = call(base, "/auth/sign-in", {"email": args.email, "password": args.password})
    TOKEN = issued["token"]
    if issued["must_change_password"]:
        call(
            base,
            "/auth/password",
            {"current_password": args.password, "new_password": args.new_password},
        )
        TOKEN = call(
            base, "/auth/sign-in", {"email": args.email, "password": args.new_password}
        )["token"]
        print("  signed in and replaced the one-time password")

    engagement = call(
        base,
        "/engagements",
        {
            "client_name": "Alpha Corporation (Private) Limited",
            "period_label": "FY2025",
            "period_start": "2024-07-01",
            "period_end": "2025-06-30",
        },
    )["id"]
    print(f"  engagement {engagement}")

    ingest = upload(base, f"/engagements/{engagement}/documents", {}, "tb.csv", TRIAL_BALANCE)
    print(
        f"  ingested {ingest['rows']} rows via {ingest['backend']}, "
        f"delta {ingest['parity_delta']}"
    )

    coverage = call(base, f"/engagements/{engagement}/classify", {})["coverage"]
    call(
        base,
        f"/engagements/{engagement}/schedules",
        {"kind": "fixed_assets", "rows": FIXED_ASSETS},
        "PUT",
    )
    pack = call(base, f"/engagements/{engagement}/pack")
    print(
        f"  mapped {coverage:.0%}; compiled {len(pack['statements'])} statements, "
        f"{len(pack['notes'])} notes, {len(pack['entries'])} adjustments, "
        f"issuable={pack['is_issuable']}"
    )

    datasets = f"/engagements/{engagement}/datasets"
    upload(base, datasets, {"kind": "bank_statement"}, "bank.csv", BANK)
    upload(base, datasets, {"kind": "cash_book"}, "cash.csv", CASH_BOOK)
    brs = call(
        base,
        f"/engagements/{engagement}/reconcile/bank",
        {"bank_balance": "301550", "cash_book_balance": "145000"},
    )
    splits = sum(1 for match in brs["matches"] if match["is_split"])
    print(
        f"  bank rec: reconciled={brs['is_reconciled']}, residual {brs['residual']}, "
        f"{len(brs['matches'])} matches ({splits} split), {len(brs['items'])} outstanding"
    )

    for kind, rows in PROCUREMENT.items():
        upload(base, datasets, {"kind": kind}, f"{kind}.csv", rows)
    three_way = call(base, f"/engagements/{engagement}/reconcile/three-way", {})
    print(
        f"  3-way: {three_way['exceptions']} exceptions, variance "
        f"{three_way['total_variance']}, clean {three_way['clean_rate']:.0%}"
    )

    upload(base, datasets, {"kind": "payment_register"}, "pay.csv", PAYMENTS)
    withholding = call(base, f"/engagements/{engagement}/tax/withholding", {})
    print(
        f"  withholding: {withholding['exceptions']} exceptions, under-deducted "
        f"{withholding['under_deducted']} on rates {withholding['rate_version']}"
    )

    upload(base, datasets, {"kind": "general_ledger"}, "gl.csv", general_ledger())
    journals = call(base, f"/engagements/{engagement}/analytics/journals", {})
    top = journals["entries"][0]
    print(
        f"  journals: {journals['population']} entries, top risk {top['ref']} "
        f"({top['explanation'][:60]}…), Benford {journals['benford']['conformity']}"
    )

    call(base, f"/engagements/{engagement}/finalise", {})
    print("  finalised")

    try:
        call(
            base,
            f"/engagements/{engagement}/corrections",
            {"code": "1010", "value": "1", "reason": "should be refused"},
        )
        print("  PROBLEM: a correction was accepted on a signed file", file=sys.stderr)
        return 1
    except urllib.error.HTTPError as exc:
        if exc.code != 409:
            raise
        print("  a correction on the signed file was correctly refused")

    again = call(
        base,
        f"/engagements/{engagement}/reconcile/bank",
        {"bank_balance": "301550", "cash_book_balance": "145000"},
    )
    print(f"  review work still available on a signed file: {again['is_reconciled']}")

    print("\nEverything worked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
