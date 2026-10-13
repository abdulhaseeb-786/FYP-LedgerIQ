"""The closed loop: read, verify, localise, escalate.

This is where the neural and symbolic halves actually meet. The model reads,
the solver checks, and when the check fails the solver says which figures could
be responsible. What happens next is deliberately conservative:

* one surviving diagnosis, plausible as a scanning error, and the source is a
  rasterised page -- send that region back for a high-resolution re-read;
* several surviving diagnoses -- do not pick one. Return them all and let a
  human look at the crops;
* no diagnosis at all -- the document is inconsistent in a way no single set of
  corrections resolves, which usually means a row was dropped entirely.

Nothing is ever silently rewritten. Every correction that gets applied is
recorded with the figure it replaced and the reason, because the output of this
pipeline ends up in a statutory filing.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from ..ledger import TrialBalance
from ..verify import (
    Cell,
    Invariant,
    RepairPlan,
    Violation,
    cell_key,
    from_trial_balance,
    localise,
)
from .backends.base import BackendUnavailable, choose
from .backends.spreadsheet import SheetCandidate, survey
from .document import Document
from .tables import extract
from .trialbalance import ColumnRoles, ExtractionResult, read_trial_balance

# A diagnosis has to look this much like a scanning error before the system is
# willing to act on it without asking. Below it, a human decides.
AUTO_REPAIR_PLAUSIBILITY = 0.75


@dataclass(slots=True)
class Escalation:
    """Something a person has to look at, with the pixels to look at it with."""

    reason: str
    cell_keys: list[str] = field(default_factory=list)
    crops: list[object] = field(default_factory=list)  # SourceRef per suspect

    def __str__(self) -> str:
        return self.reason


@dataclass(slots=True)
class IngestResult:
    document: Document
    trial_balance: TrialBalance
    roles: ColumnRoles
    violations: list[Violation] = field(default_factory=list)
    plan: RepairPlan | None = None
    escalations: list[Escalation] = field(default_factory=list)
    skipped_rows: list[str] = field(default_factory=list)
    # What the reader decided for the user: which sheet, and what it left.
    notes: list[str] = field(default_factory=list)
    # The other trial balances in the same file, so the caller can offer them.
    candidates: list[SheetCandidate] = field(default_factory=list)

    @property
    def backend(self) -> str:
        return self.document.backend

    @property
    def needs_review(self) -> bool:
        return bool(self.escalations or self.violations)

    @property
    def pages(self) -> int:
        return len(self.document)


def ingest(
    path: str | Path,
    *,
    period_label: str = "",
    allow_vision: bool = True,
    document_id: str | None = None,
    sheet: str | None = None,
) -> IngestResult:
    """Read a document into a verified trial balance."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)

    document_id = document_id or uuid.uuid4().hex[:12]
    backend = choose(path, allow_vision=allow_vision)
    # `hasattr(backend, "survey")` was the first version of this test and was
    # quietly always false -- survey is a module function, not a method -- so
    # an explicitly chosen sheet was accepted and then ignored. A declared
    # capability cannot go wrong the same way.
    document = (
        backend.read(path, document_id, sheet)
        if sheet and getattr(backend, "supports_sheets", False)
        else backend.read(path, document_id)
    )

    tables = extract(document)
    if not tables:
        raise BackendUnavailable(f"{path.name}: {backend.name} found no tabular content")

    # The trial balance is the largest table; smaller ones on the same document
    # are covering schedules and are read separately by the modules that want
    # them, not merged in here.
    table = max(tables, key=len)
    extraction = read_trial_balance(table, document, period_label=period_label)

    result = IngestResult(
        document=document,
        trial_balance=extraction.trial_balance,
        roles=extraction.roles,
        skipped_rows=extraction.skipped,
        notes=list(document.notes),
        candidates=survey(path) if path.suffix.lower() in (".xlsx", ".xlsm") else [],
    )
    _verify(result, extraction)
    return result


def _verify(result: IngestResult, extraction: ExtractionResult) -> None:
    if not extraction.trial_balance.postable:
        result.escalations.append(Escalation("no readable rows in the document"))
        return

    model = from_trial_balance(extraction.trial_balance)
    _add_printed_totals(model, extraction)
    result.violations = model.check()
    if not result.violations:
        return

    plan = localise(model.cells, model.invariants)
    result.plan = plan

    if plan.status != "solved" or not plan.diagnoses:
        result.escalations.append(
            Escalation(
                "no set of corrections restores the document; a row was probably dropped",
                cell_keys=sorted({key for v in result.violations for key in v.invariant.terms}),
            )
        )
        return

    best = plan.best
    if plan.is_ambiguous or best.plausibility < AUTO_REPAIR_PLAUSIBILITY:
        result.escalations.append(
            Escalation(
                _ambiguity_reason(plan),
                cell_keys=plan.suspect_cells,
                crops=[model.cells[key].source for key in plan.suspect_cells if key in model.cells],
            )
        )
        return

    result.escalations.append(
        Escalation(
            f"one likely misread figure: {best}. {best.repairs[0].rationale}",
            cell_keys=[repair.cell_key for repair in best.repairs],
            crops=[repair.source for repair in best.repairs],
        )
    )


def _add_printed_totals(model, extraction: ExtractionResult) -> None:
    """Constrain each side against the total the document prints for it.

    Which column a figure was printed in is structural -- a number sitting
    under "Credit" is a credit -- and is far more robust than the digits
    themselves. Taking the side as given, the sum of each side is a linear
    constraint against an independently printed figure, and it is the presence
    of that second constraint that lets the localiser distinguish between
    otherwise identical suspects.
    """
    totals = extraction.printed_totals
    if totals is None or not totals.is_usable:
        return

    lines = extraction.trial_balance.lines
    for side, printed in (("debit", totals.debit), ("credit", totals.credit)):
        members = [
            index
            for index, line in enumerate(lines)
            if not line.is_subtotal and line.balance and (line.balance > 0) == (side == "debit")
        ]
        if not members:
            continue

        key = f"printed:{side}_total"
        model.add_cell(
            Cell(key=key, value=printed, label=f"printed {side} total", source=totals.source)
        )
        sign = Decimal(1) if side == "debit" else Decimal(-1)
        terms = {cell_key(index): sign for index in members}
        terms[key] = Decimal(-1)
        model.add(
            Invariant(
                name=f"printed_{side}_total",
                terms=terms,
                explain=f"Extracted {side}s must sum to the {side} total printed on the document.",
            )
        )


def _ambiguity_reason(plan: RepairPlan) -> str:
    if plan.is_ambiguous:
        return (
            f"{len(plan.diagnoses)} figures could each explain the imbalance; "
            "re-read all of them before accepting any"
        )
    return "the only available correction does not look like a scanning error"


def apply_to_trial_balance(trial_balance: TrialBalance, cells: dict[str, Cell]) -> TrialBalance:
    """Write repaired cell values back onto the trial balance they came from."""
    patched = trial_balance.copy()
    for index, line in enumerate(patched.lines):
        cell = cells.get(cell_key(index))
        if cell is not None:
            line.balance = cell.value
    return patched
