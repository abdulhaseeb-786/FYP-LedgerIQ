"""Write the walkthrough's fixtures out as CSV files.

`walkthrough.py` and `demo.py` drive the product over HTTP and hold their data
in memory, which is right for a smoke test and useless for someone sitting in
front of the application with a file picker open. This writes the same figures
to disk so every screen can be exercised by hand, with files that are already
known to parse.

    python scripts/sample_files.py ../sample-data
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import walkthrough as w  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "sample-data").resolve()

# The one dataset `walkthrough.py` never uploads, so it has no fixture to
# borrow: purchase invoices, for the sales tax input half of M5. Written to
# exercise every branch of the assessment in `tax/sales_tax.py` -- an allowed
# claim, an arithmetic mismatch, and each of the three grounds that disallow a
# claim outright, in the order the assessor tests them.
PURCHASE_REGISTER = [
    ["Invoice", "Date", "Supplier", "STRN", "Taxable value", "Input tax", "Rate", "Tax invoice"],
    # Standard rate, claimed correctly at 18%.
    ["STI-1", "12/08/2024", "Al-Karam Stationers", "17-00-9999-001-11", "400000", "72000", "standard", "yes"],
    # 55,000 claimed where 18% of 250,000 is 45,000: over-claimed by 10,000.
    ["STI-2", "03/10/2024", "Khan Traders", "17-00-9999-002-22", "250000", "55000", "standard", "yes"],
    # Arithmetic is right, but the supplier has no sales tax registration.
    ["STI-3", "19/11/2024", "Sigma Logistics", "", "180000", "32400", "standard", "yes"],
    # Arithmetic is right, but no tax invoice is held for it.
    ["STI-4", "07/01/2025", "Zahid Electrical", "17-00-9999-004-44", "120000", "21600", "standard", "no"],
    # Exempt under the Sixth Schedule: not claimable at all, whatever was paid.
    ["STI-5", "22/02/2025", "Metro Cash & Carry", "17-00-9999-005-55", "90000", "16200", "exempt", "yes"],
    # Reduced rate goods at 10%, claimed correctly.
    ["STI-6", "14/04/2025", "Ahmed & Co", "17-00-9999-006-66", "300000", "30000", "reduced", "yes"],
]


def write(name: str, rows: list[list[str]]) -> None:
    path = OUT / name
    # newline="" is what stops csv doubling the line endings on Windows, which
    # a spreadsheet reader shows as a blank row between every record.
    with path.open("w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows(rows)
    print(f"  {name:34} {len(rows) - 1:>5} rows")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"Writing sample files to {OUT}\n")

    print("Statements (M1-2-3) — upload under Source document")
    write("01-trial-balance.csv", w.TRIAL_BALANCE)

    print("\nBank reconciliation (M4)")
    write("02-bank-statement.csv", w.BANK)
    write("03-cash-book.csv", w.CASH_BOOK)

    print("\nThree-way match (M6)")
    for kind, rows in w.PROCUREMENT.items():
        write(f"04-{kind.replace('_', '-')}.csv", rows)

    print("\nTax review (M5)")
    write("05-payment-register.csv", w.PAYMENTS)
    write("05-purchase-register.csv", PURCHASE_REGISTER)

    print("\nAudit analytics (M8)")
    write("06-general-ledger.csv", w.general_ledger())

    print("\nYear-end schedules (M2)")
    write("07-fixed-assets.csv", w.FIXED_ASSETS)

    # A file the reader is meant to refuse, so the failure path can be seen on
    # purpose rather than stumbled into.
    print("\nDeliberately broken, for testing the refusal path")
    write(
        "99-not-a-trial-balance.csv",
        [["Dear Sir"], ["Please find attached our audited accounts."], ["Regards"]],
    )

    print(f"\nDone. {len(list(OUT.glob('*.csv')))} files in {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
