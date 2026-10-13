"""Resource limits, in one place.

Every one of these exists because without it some input makes the application
hang, exhaust memory, or spend an unbounded amount of time in a solver. They
are not arbitrary: each is derived from what the target machine can actually do
and each is enforced at the point the resource is consumed, not merely
documented.

Raising one is a supported operation -- a firm with a bigger machine can lift
the row cap -- so they are configuration rather than constants scattered
through the code.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Limits:
    # --- Uploads ------------------------------------------------------------
    # A trial balance is kilobytes; a scanned ledger is tens of megabytes. Two
    # hundred is generous and still refuses the 4 GB file that would otherwise
    # be copied twice on a laptop with 8 GB of RAM.
    max_upload_bytes: int = 200 * 1024 * 1024
    max_filename_length: int = 200

    # Spreadsheet archives expand. A 50 KB .xlsx that unpacks to 8 GB of XML is
    # a decompression bomb, and openpyxl will happily try. Anything expanding
    # by more than this ratio, or beyond the absolute cap, is refused.
    max_archive_ratio: int = 200
    max_archive_bytes: int = 1024 * 1024 * 1024

    # --- Documents ----------------------------------------------------------
    max_pages: int = 500
    # Above this the vision model is the wrong tool and the operator should be
    # splitting the document.
    max_vision_pages: int = 100
    max_words_per_page: int = 50_000

    # --- Ledger -------------------------------------------------------------
    # Ten thousand accounts is a very large chart. Beyond it the localiser's
    # candidate enumeration stops being interactive.
    max_accounts: int = 10_000
    max_journal_entries: int = 50_000
    max_ledger_entries: int = 500_000

    # --- Solvers ------------------------------------------------------------
    # Error localisation is called on every ingest, so it has to stay snappy.
    localisation_seconds: float = 10.0
    # The analytic single-constraint path is linear and cheap, so it can look
    # at a whole large chart.
    localisation_max_cells: int = 20_000
    # The mixed-integer path is not. Beyond a few hundred candidates the model
    # takes longer to build than anyone will wait, and the answer -- hundreds
    # of equally good diagnoses -- would be unreadable anyway.
    milp_max_cells: int = 400
    # Reconciliation is an explicit user action and may take longer.
    reconciliation_seconds: float = 30.0
    max_reconciliation_entries: int = 5_000
    # Candidate generation is combinatorial in the group size; this caps the
    # model before CBC ever sees it.
    max_candidates: int = 200_000

    # --- Analytics ----------------------------------------------------------
    max_anomaly_entries: int = 200_000

    # --- API ----------------------------------------------------------------
    default_page_size: int = 200
    max_page_size: int = 2_000
    # Long enough for a large export, short enough that a wedged request is
    # noticed rather than accumulating.
    request_timeout_seconds: float = 300.0

    # --- Authentication -----------------------------------------------------
    max_failed_logins: int = 5
    lockout_seconds: int = 900
    session_hours: int = 12
    min_password_length: int = 12


LIMITS = Limits()


def page_size(requested: int | None, limits: Limits = LIMITS) -> int:
    if requested is None:
        return limits.default_page_size
    return max(1, min(requested, limits.max_page_size))
