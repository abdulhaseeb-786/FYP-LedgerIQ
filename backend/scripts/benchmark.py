"""How the pipeline behaves as a chart of accounts gets large.

Run before any release. The numbers that matter are the localiser and the
reconciliation solver, because both are combinatorial and both sit in front of
a user waiting for an answer.

    python scripts/benchmark.py
"""

from __future__ import annotations

import csv
import random
import tempfile
import time
from datetime import date, timedelta
from decimal import Decimal
from functools import partial
from pathlib import Path

from ledgeriq.coa import LexicalMatcher, load, normalise
from ledgeriq.ingest import ingest
from ledgeriq.money import money
from ledgeriq.recon import Entry, reconcile
from ledgeriq.verify import from_trial_balance, localise

NAMES = [
    "Cash At Bank",
    "Trade Debtors",
    "Plant & Machinery",
    "Sundry Creditors",
    "Local Sales",
    "Cost Of Goods Sold",
    "Salaries & Wages",
    "Rent Expense",
    "Accum. Depreciation",
    "Prepaid Insurance",
    "Motor Vehicles",
    "Stock In Trade",
]


def trial_balance(size: int, seed: int = 7) -> Path:
    """A balanced trial balance of ``size`` rows, with a suspense row to square it."""
    rng = random.Random(seed)
    rows = [["Code", "Account Description", "Debit", "Credit"]]
    running = Decimal(0)

    for index in range(size - 1):
        amount = Decimal(rng.randint(1000, 900000))
        debit = rng.random() < 0.5
        running += amount if debit else -amount
        rows.append(
            [
                f"{1000 + index}",
                f"{rng.choice(NAMES)} {index}",
                f"{amount:.2f}" if debit else "",
                "" if debit else f"{amount:.2f}",
            ]
        )

    rows.append(
        [
            "9999",
            "Suspense",
            f"{-running:.2f}" if running < 0 else "",
            f"{running:.2f}" if running > 0 else "",
        ]
    )

    path = Path(tempfile.mkdtemp()) / "trial-balance.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows(rows)
    return path


def timed(work):
    started = time.perf_counter()
    result = work()
    return result, (time.perf_counter() - started) * 1000


def measure_pipeline() -> None:
    print("Ingest, classification and error localisation")
    print(f"{'rows':>7} {'ingest':>10} {'classify':>10} {'localise':>10}  candidates")

    taxonomy = load()
    matcher = LexicalMatcher(taxonomy)

    for size in (500, 2000, 5000, 10000):
        path = trial_balance(size)

        result, ingest_ms = timed(partial(ingest, path, period_label="FY2025"))
        _, classify_ms = timed(
            partial(normalise, result.trial_balance, taxonomy=taxonomy, matcher=matcher)
        )

        # Corrupt one figure. This is the expensive path: the localiser has to
        # consider every cell the failing constraint touches.
        postable = result.trial_balance.postable
        postable[len(postable) // 2].balance += Decimal(30000)

        model = from_trial_balance(result.trial_balance)
        plan, solve_ms = timed(partial(localise, model.cells, model.invariants))

        print(
            f"{size:>7} {ingest_ms:>9.0f}ms {classify_ms:>9.0f}ms {solve_ms:>9.0f}ms  "
            f"{len(plan.diagnoses)}"
        )


def measure_reconciliation() -> None:
    print("\nBank reconciliation (set-packing solve)")
    print(f"{'entries':>7} {'candidates':>12} {'solve':>10}  matched")

    for size in (100, 300, 600, 1000):
        rng = random.Random(11)
        start = date(2025, 6, 1)

        cash, bank = [], []
        for index in range(size):
            amount = money(str(rng.randint(1000, 500000)))
            when = start + timedelta(days=rng.randint(0, 25))
            cash.append(
                Entry(f"CB-{index}", -amount, when, f"Cheque {90000 + index} to supplier")
            )
            # Nine in ten clear; the rest stay outstanding, as they would.
            if rng.random() < 0.9:
                bank.append(
                    Entry(
                        f"BK-{index}",
                        -amount,
                        when + timedelta(days=rng.randint(0, 3)),
                        f"CHQ {90000 + index} CLG",
                    )
                )

        result, solve_ms = timed(
            partial(
                reconcile,
                bank,
                cash,
                as_at=date(2025, 6, 30),
                bank_balance=money("0"),
                cash_book_balance=money("0"),
            )
        )
        print(
            f"{len(cash) + len(bank):>7} {'-':>12} {solve_ms:>9.0f}ms  "
            f"{len(result.matching.matches)}"
        )


if __name__ == "__main__":
    measure_pipeline()
    measure_reconciliation()
