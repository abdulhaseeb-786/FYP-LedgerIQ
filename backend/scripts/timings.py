"""How long each module actually takes, end to end over HTTP.

Measures what a user waits for, not what a function takes: every figure below
includes the request, the work, the database write and the response. Run it
against a live backend after any change that touches a solver.

    python scripts/timings.py --email you@firm.pk --password ...
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time
import urllib.error
import urllib.request

import walkthrough
from walkthrough import (
    BANK,
    CASH_BOOK,
    FIXED_ASSETS,
    PAYMENTS,
    PROCUREMENT,
    TRIAL_BALANCE,
    call,
    general_ledger,
    upload,
)

PURCHASES = [
    ["Invoice No", "Date", "Supplier", "STRN", "Taxable Value", "Input Tax", "Rate", "Tax Invoice"],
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
]


def fetch(base: str, path: str) -> int:
    """A binary response, such as the exported workbook."""
    request = urllib.request.Request(
        base + path, headers={"Authorization": f"Bearer {walkthrough.TOKEN}"}
    )
    with urllib.request.urlopen(request) as response:
        return len(response.read())


def timed(label: str, work) -> tuple[str, float]:
    started = time.perf_counter()
    work()
    return label, (time.perf_counter() - started) * 1000


def one_run(base: str, attempt: int, ledger: list[list[str]]) -> list[tuple[str, float]]:
    """Time every module once against a throwaway engagement.

    A function rather than a loop body so that the closures below capture this
    call's `path` and not whatever a loop variable held by the time they ran.
    """
    engagement = call(
        base,
        "/engagements",
        {
            "client_name": f"Timing Run {attempt}",
            "period_label": "FY2025",
            "period_start": "2024-07-01",
            "period_end": "2025-06-30",
        },
    )["id"]
    path = f"/engagements/{engagement}"

    steps = [
        timed(
            "M7  ingest trial balance",
            lambda: upload(base, f"{path}/documents", {}, "tb.csv", TRIAL_BALANCE),
        ),
        timed("M1  map chart of accounts", lambda: call(base, f"{path}/classify", {})),
        timed(
            "    enter fixed asset schedule",
            lambda: call(
                base, f"{path}/schedules", {"kind": "fixed_assets", "rows": FIXED_ASSETS}, "PUT"
            ),
        ),
        timed("M2+M3  adjust and compile statements", lambda: call(base, f"{path}/pack")),
        # The export returns a workbook, not JSON, so it is fetched raw.
        timed("M9  export the Excel pack", lambda: fetch(base, f"{path}/export")),
    ]

    for kind, rows in (
        ("bank_statement", BANK),
        ("cash_book", CASH_BOOK),
        ("payment_register", PAYMENTS),
        ("purchase_register", PURCHASES),
        *PROCUREMENT.items(),
    ):
        upload(base, f"{path}/datasets", {"kind": kind}, f"{kind}.csv", rows)

    steps += [
        timed(
            "    upload general ledger (401 rows)",
            lambda: upload(
                base, f"{path}/datasets", {"kind": "general_ledger"}, "gl.csv", ledger
            ),
        ),
        timed(
            "M4  bank reconciliation",
            lambda: call(
                base,
                f"{path}/reconcile/bank",
                {"bank_balance": "301550", "cash_book_balance": "145000"},
            ),
        ),
        timed("M6  three-way matching", lambda: call(base, f"{path}/reconcile/three-way", {})),
        timed("M5  withholding tax review", lambda: call(base, f"{path}/tax/withholding", {})),
        timed(
            "M5  sales tax input validation",
            lambda: call(base, f"{path}/tax/sales", {"output_tax": "20000"}),
        ),
        timed("M8  journal entry testing", lambda: call(base, f"{path}/analytics/journals", {})),
        timed("    analytical ratios", lambda: call(base, f"{path}/analytics")),
        timed("    finalise", lambda: call(base, f"{path}/finalise", {})),
    ]

    call(base, f"{path}/reopen", {"reason": "timing run"})
    call(base, path, method="DELETE")
    return steps


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    base = args.base

    try:
        call(base, "/health")
    except urllib.error.URLError:
        print(f"No backend at {base}.", file=sys.stderr)
        return 1

    walkthrough.TOKEN = call(
        base, "/auth/sign-in", {"email": args.email, "password": args.password}
    )["token"]

    ledger = general_ledger()
    runs: dict[str, list[float]] = {}

    for attempt in range(args.repeat):
        for label, elapsed in one_run(base, attempt, ledger):
            runs.setdefault(label, []).append(elapsed)

    print(f"\nMedian of {args.repeat} runs, milliseconds\n")
    print(f"{'step':<40} {'median':>9} {'worst':>9}")
    print("-" * 60)

    total = 0.0
    for label, samples in runs.items():
        median = statistics.median(samples)
        total += median
        print(f"{label:<40} {median:>8.0f}ms {max(samples):>8.0f}ms")

    print("-" * 60)
    print(f"{'every module, one client':<40} {total / 1000:>8.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
