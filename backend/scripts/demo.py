"""Load a complete worked engagement, for a demonstration or a cold start.

Runs the whole pipeline against a running backend: ingest a trial balance,
map the chart of accounts, supply the supporting schedules, and compile the
statutory pack. Leaves an engagement in the database ready to open.

    python -m ledgeriq                 # in one terminal
    python scripts/demo.py             # in another
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import urllib.error
import urllib.request
import uuid

TRIAL_BALANCE = [
    ["Code", "Account Description", "Debit", "Credit"],
    ["1010", "Cash At Bank", "520,000.00", ""],
    ["1050", "A/C Receivable - Local", "840,000.00", ""],
    ["1300", "Prepaid Insurance", "120,000.00", ""],
    ["1400", "Plant & Machinery", "2,000,000.00", ""],
    ["1410", "Motor Vehicles", "1,200,000.00", ""],
    ["1450", "Accum. Depreciation - Plant", "", "400,000.00"],
    ["2010", "Sundry Creditors", "", "1,930,000.00"],
    ["3010", "Paid Up Capital", "", "1,000,000.00"],
    ["3020", "Retained Earnings", "", "370,000.00"],
    ["4010", "Local Sales", "", "4,200,000.00"],
    ["5010", "Cost Of Goods Sold", "2,600,000.00", ""],
    ["6010", "Salaries & Wages", "620,000.00", ""],
    ["", "Total", "7,900,000.00", "7,900,000.00"],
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

PREPAYMENTS = [
    {
        "ref": "PP-1",
        "description": "Annual insurance premium",
        "amount": "120000",
        "covers_from": "2025-01-01",
        "covers_to": "2025-12-31",
        "expense_line": "PL.ADMIN",
    }
]

ACCRUALS = [
    {
        "ref": "AC-1",
        "description": "Audit fee for the year",
        "amount": "150000",
        "expense_line": "PL.ADMIN",
        "basis": "engagement letter",
    }
]

DEBTORS = [
    {"customer": "Alpha Traders", "amount": "500000", "due_date": "2025-05-01"},
    {"customer": "Beta Mills", "amount": "340000", "due_date": "2024-03-01"},
]

ENTITY = [
    {
        "incorporation": "Pakistan",
        "registered_office": "Plot 14, S.I.T.E., Karachi",
        "principal_activity": "manufacture and sale of industrial fittings",
    }
]


def call(base: str, path: str, payload=None, method="POST"):
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        base + path, data=data, method=method, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request) as response:
        body = response.read()
    return json.loads(body) if body else None


def upload(base: str, engagement_id: str, rows: list[list[str]]) -> dict:
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\r\n").writerows(rows)

    boundary = f"----ledgeriq{uuid.uuid4().hex}"
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file";'
        f' filename="trial-balance.csv"\r\nContent-Type: text/csv\r\n\r\n'
    ).encode()
    body += buffer.getvalue().encode() + f"\r\n--{boundary}--\r\n".encode()

    request = urllib.request.Request(
        f"{base}/engagements/{engagement_id}/documents",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(request) as response:
        return json.loads(response.read())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--client", default="Alpha Corporation (Private) Limited")
    args = parser.parse_args()

    try:
        health = call(args.base, "/health", method="GET")
    except urllib.error.URLError:
        print(f"no backend at {args.base}. Start it with: python -m ledgeriq", file=sys.stderr)
        return 1

    print(f"taxonomy {health['taxonomy_version']}, tax rates {health['rate_version']}")

    engagement = call(
        args.base,
        "/engagements",
        {
            "client_name": args.client,
            "period_label": "FY2025",
            "period_start": "2024-07-01",
            "period_end": "2025-06-30",
        },
    )
    engagement_id = engagement["id"]
    print(f"engagement {engagement_id}")

    report = upload(args.base, engagement_id, TRIAL_BALANCE)
    print(f"  read {report['rows']} rows via {report['backend']} ({report['columns']})")
    for escalation in report["escalations"]:
        print(f"  ! {escalation}")

    classified = call(args.base, f"/engagements/{engagement_id}/classify", {})
    print(f"  mapped {classified['coverage']:.0%} of the chart")

    for kind, rows in (
        ("fixed_assets", FIXED_ASSETS),
        ("prepayments", PREPAYMENTS),
        ("accruals", ACCRUALS),
        ("debtors", DEBTORS),
        ("entity", ENTITY),
    ):
        call(
            args.base,
            f"/engagements/{engagement_id}/schedules",
            {"kind": kind, "rows": rows},
            "PUT",
        )
    print(f"  supplied {len(FIXED_ASSETS)} assets, {len(DEBTORS)} debtors and the entity profile")

    pack = call(args.base, f"/engagements/{engagement_id}/pack", method="GET")
    print(f"  posted {len(pack['entries'])} adjusting entries")
    print(f"  compiled {len(pack['statements'])} statements and {len(pack['notes'])} notes")

    if pack["is_issuable"]:
        print("  pack is issuable")
    else:
        for exception in pack["exceptions"]:
            print(f"  ! {exception}")

    print(f"\nOpen the workspace and select {args.client}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
