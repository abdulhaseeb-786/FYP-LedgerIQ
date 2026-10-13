"""Error localisation.

When an invariant fails we do not know *which* figure the vision model got
wrong -- only that the set as a whole is inconsistent. Finding the smallest set
of cells whose correction restores every invariant at once is a
minimum-cardinality diagnosis problem, and it is the one place in the system
where an optimiser is genuinely required rather than decorative.

    minimise   sum_j  w_j * z_j            (+ a tie-break on correction size)
    subject to sum_j  a_ij * d_j = -r_i    for every violated invariant i
               -M z_j <= d_j <= M z_j      d_j may only move if cell j is blamed
               z_j in {0, 1}

The important caveat, and the reason this module does not just return one
answer: a single failing constraint over n cells admits n equally optimal
one-cell diagnoses. Any of them restores parity. Declaring one of them "the
error" would be a guess dressed up as a proof.

So we enumerate the alternative optima with no-good cuts and rank them by how
much a correction *looks like a scanning error*. Ambiguity shrinks as more
independent constraints touch the same cells -- printed subtotals, note
schedules, cross-page carry-forwards -- which is precisely why the extractor is
told to keep subtotal rows rather than discard them.

One case does not need the solver at all, and it is the common one. When
exactly one invariant has failed, every single-cell diagnosis can be written
down directly: cell j absorbs the whole residual by moving -r/a_j, and since
some single cell always can, the minimum cardinality is one. Running a
mixed-integer program to discover that is not just wasteful -- on a ten
thousand row chart it is the difference between milliseconds and never
finishing. The MILP is reserved for the case it is actually needed: two or more
constraints failing at once, where the corrections interact.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

import pulp

from ..limits import LIMITS
from ..money import quantise
from .invariants import Cell, Invariant, Severity, Violation, check

# Everything is solved in integer paisa. CBC is a floating point solver and we
# are not handing it 1234.565.
SCALE = Decimal(100)

# Cheapest possible blame cost, so a fully confident cell is still repairable
# rather than infinitely expensive.
_MIN_BLAME = 0.25

# How many alternative diagnoses of the same size are worth showing a reviewer
# before the answer is just "look at the whole page yourself".
MAX_ALTERNATIVES = 8


@dataclass(slots=True)
class Repair:
    cell_key: str
    label: str
    old_value: Decimal
    new_value: Decimal
    source: object | None = None
    rationale: str = ""
    plausibility: float = 0.0

    @property
    def delta(self) -> Decimal:
        return quantise(self.new_value - self.old_value)


@dataclass(slots=True)
class Diagnosis:
    """One self-consistent explanation of why the document does not balance."""

    repairs: list[Repair]
    blame_cost: float

    @property
    def size(self) -> int:
        return len(self.repairs)

    @property
    def plausibility(self) -> float:
        """Weakest link. A diagnosis is only as credible as its worst repair."""
        return min((r.plausibility for r in self.repairs), default=0.0)

    @property
    def cells(self) -> frozenset[str]:
        return frozenset(r.cell_key for r in self.repairs)

    def __str__(self) -> str:
        return "; ".join(
            f"{r.label or r.cell_key} {r.old_value} -> {r.new_value}" for r in self.repairs
        )


@dataclass(slots=True)
class RepairPlan:
    status: str  # solved | infeasible | not_needed | <solver status>
    diagnoses: list[Diagnosis] = field(default_factory=list)
    violations: list[Violation] = field(default_factory=list)
    message: str = ""
    # Set when the search space was too large to consider in full and was
    # narrowed. The answer is then "the best explanation among the figures we
    # looked at", which is a materially weaker claim and has to be said.
    searched: int = 0
    considered: int = 0

    @property
    def was_narrowed(self) -> bool:
        return bool(self.considered) and self.searched < self.considered

    @property
    def ok(self) -> bool:
        return self.status in ("solved", "not_needed")

    @property
    def best(self) -> Diagnosis | None:
        return self.diagnoses[0] if self.diagnoses else None

    @property
    def repairs(self) -> list[Repair]:
        return self.best.repairs if self.best else []

    @property
    def is_ambiguous(self) -> bool:
        """True when more than one explanation survives ranking.

        The UI uses this to decide between auto-applying a correction and
        sending every candidate cell back for a high-resolution re-read.
        """
        return len(self.diagnoses) > 1

    @property
    def suspect_cells(self) -> list[str]:
        """Every cell implicated by any surviving diagnosis, best first."""
        seen: list[str] = []
        for diagnosis in self.diagnoses:
            for repair in diagnosis.repairs:
                if repair.cell_key not in seen:
                    seen.append(repair.cell_key)
        return seen


def localise(
    cells: dict[str, Cell],
    invariants: list[Invariant],
    *,
    max_repairs: int | None = None,
    max_alternatives: int = MAX_ALTERNATIVES,
    time_limit: float = LIMITS.localisation_seconds,
    max_cells: int = LIMITS.localisation_max_cells,
) -> RepairPlan:
    """Find the smallest sets of cell corrections that satisfy every invariant."""
    blocking = [i for i in invariants if i.severity is Severity.BLOCKING]
    violations = check(cells, blocking)
    if not violations:
        return RepairPlan(status="not_needed")

    # Only cells that a violated invariant actually touches are candidates;
    # dragging the whole document into the model makes CBC crawl.
    involved = {k for v in violations for k in v.invariant.terms}
    unlocked = sorted(k for k in involved if not cells[k].locked)
    if not unlocked:
        return RepairPlan(
            status="infeasible",
            violations=violations,
            message="every cell in the failing constraints is locked",
        )

    # On a very large chart every figure is a candidate and the model becomes
    # both slow to build and useless to read: a thousand equally-good one-cell
    # diagnoses tell a reviewer nothing. The search is narrowed to the figures
    # the extractor was least sure about, and the plan records that it was.
    considered = len(unlocked)
    candidates = unlocked
    if considered > max_cells:
        candidates = sorted(
            sorted(unlocked, key=lambda key: (cells[key].confidence, key))[:max_cells]
        )

    # One failing constraint has a closed-form answer. See the module docstring.
    if len(violations) == 1 and (max_repairs is None or max_repairs >= 1):
        return _single_constraint(
            cells, violations[0], candidates, max_alternatives, considered
        )

    # Beyond this the model stops being interactive, and a diagnosis nobody can
    # wait for is not a diagnosis.
    if len(candidates) > LIMITS.milp_max_cells:
        candidates = sorted(
            sorted(candidates, key=lambda key: (cells[key].confidence, key))[
                : LIMITS.milp_max_cells
            ]
        )

    bound = _big_m(cells, violations)
    problem, delta, blamed = _build(cells, blocking, candidates, bound, max_repairs)
    if problem is None:
        return RepairPlan(status="infeasible", violations=violations, message=blamed)

    solver = pulp.PULP_CBC_CMD(msg=False, timeLimit=time_limit)
    diagnoses: list[Diagnosis] = []
    smallest: int | None = None

    for _ in range(max_alternatives):
        try:
            problem.solve(solver)
        except pulp.PulpSolverError as exc:
            # Localisation is a convenience over the top of the parity check;
            # if the solver is unavailable the violation is still reported.
            return RepairPlan(
                status="unavailable",
                violations=violations,
                message=f"the solver could not be run: {str(exc)[:160]}",
                searched=len(candidates),
                considered=considered,
            )
        status = pulp.LpStatus[problem.status]
        if status != "Optimal":
            if not diagnoses:
                return RepairPlan(
                    status="infeasible" if status == "Infeasible" else status.lower(),
                    violations=violations,
                    message=f"solver returned {status}",
                    searched=len(candidates),
                    considered=considered,
                )
            break

        diagnosis = _read_solution(cells, candidates, delta)
        if not diagnosis.repairs:
            break
        if smallest is None:
            smallest = diagnosis.size
        elif diagnosis.size > smallest:
            # Larger explanations are strictly worse; stop rather than list them.
            break

        diagnoses.append(diagnosis)
        _forbid(problem, blamed, diagnosis.cells, len(diagnoses))

    diagnoses.sort(key=lambda d: (d.size, -d.plausibility, d.blame_cost))
    plan = RepairPlan(
        status="solved",
        diagnoses=diagnoses,
        violations=violations,
        searched=len(candidates),
        considered=considered,
    )
    if plan.was_narrowed:
        plan.message = (
            f"{considered} figures could be involved; the search was narrowed to the "
            f"{len(candidates)} the extractor was least confident about"
        )
    return plan


def _single_constraint(
    cells: dict[str, Cell],
    violation: Violation,
    candidates: list[str],
    max_alternatives: int,
    considered: int,
) -> RepairPlan:
    """Every one-cell explanation of a single failing invariant.

    ``residual + a_j * d_j = 0`` for the one constraint, so ``d_j = -r / a_j``.
    Each candidate gives exactly one diagnosis, and they are all the same size,
    so ranking is entirely by how much the correction looks like a real
    scanning error.
    """
    residual = violation.residual
    diagnoses: list[Diagnosis] = []

    for key in candidates:
        coefficient = violation.invariant.terms.get(key)
        if not coefficient:
            continue

        cell = cells[key]
        # Quantised to the reporting precision: a repair of 1/3 of a rupee is
        # not a figure anyone printed.
        moved = quantise(-residual / coefficient)
        if moved == 0:
            continue

        new_value = quantise(cell.value + moved)
        rationale, plausibility = explain(cell.value, new_value)
        diagnoses.append(
            Diagnosis(
                repairs=[
                    Repair(
                        cell_key=key,
                        label=cell.label,
                        old_value=cell.value,
                        new_value=new_value,
                        source=cell.source,
                        rationale=rationale,
                        plausibility=plausibility,
                    )
                ],
                blame_cost=_blame_cost(cell),
            )
        )

    diagnoses.sort(key=lambda d: (-d.plausibility, d.blame_cost))
    plan = RepairPlan(
        status="solved" if diagnoses else "infeasible",
        diagnoses=diagnoses[:max_alternatives],
        violations=[violation],
        searched=len(candidates),
        considered=considered,
    )
    if not diagnoses:
        plan.message = "no single figure can account for the difference"
    elif len(diagnoses) > max_alternatives:
        plan.message = (
            f"{len(diagnoses)} figures could each explain it; the "
            f"{max_alternatives} most plausible are shown"
        )
    elif plan.was_narrowed:
        plan.message = (
            f"{considered} figures could be involved; the search was narrowed to the "
            f"{len(candidates)} the extractor was least confident about"
        )
    return plan


def _build(
    cells: dict[str, Cell],
    invariants: list[Invariant],
    candidates: list[str],
    bound: int,
    max_repairs: int | None,
):
    problem = pulp.LpProblem("error_localisation", pulp.LpMinimize)

    delta = {
        k: pulp.LpVariable(f"d_{_slug(k)}", lowBound=-bound, upBound=bound, cat="Integer")
        for k in candidates
    }
    blamed = {k: pulp.LpVariable(f"z_{_slug(k)}", cat="Binary") for k in candidates}
    magnitude = {
        k: pulp.LpVariable(f"t_{_slug(k)}", lowBound=0, upBound=bound) for k in candidates
    }

    for k in candidates:
        problem += delta[k] <= bound * blamed[k]
        problem += delta[k] >= -bound * blamed[k]
        problem += magnitude[k] >= delta[k]
        problem += magnitude[k] >= -delta[k]

    for inv in invariants:
        residual = int(inv.residual(cells) * SCALE)
        terms = [
            float(coefficient) * delta[key]
            for key, coefficient in inv.terms.items()
            if key in delta
        ]
        if not terms:
            if residual != 0:
                return None, None, (
                    f"{inv.name} cannot be satisfied by any of the figures considered"
                )
            continue
        problem += pulp.lpSum(terms) == -residual, f"inv_{_slug(inv.name)}"

    if max_repairs is not None:
        problem += pulp.lpSum(blamed.values()) <= max_repairs

    # Cardinality dominates; the magnitude term only breaks ties between
    # diagnoses that blame the same number of cells.
    tie_break = 1.0 / (float(bound) * max(len(candidates), 1) * 10)
    problem += pulp.lpSum(
        _blame_cost(cells[k]) * blamed[k] + tie_break * magnitude[k] for k in candidates
    )
    return problem, delta, blamed


def _forbid(problem, blamed, cells_to_exclude: frozenset[str], index: int) -> None:
    """No-good cut: never propose this exact set of cells again."""
    problem += (
        pulp.lpSum(blamed[k] for k in cells_to_exclude) <= len(cells_to_exclude) - 1,
        f"nogood_{index}",
    )


def _read_solution(cells, candidates, delta) -> Diagnosis:
    repairs = []
    cost = 0.0
    for key in candidates:
        moved = round(delta[key].value() or 0)
        if moved == 0:
            continue
        cell = cells[key]
        new_value = quantise(cell.value + Decimal(moved) / SCALE)
        rationale, plausibility = explain(cell.value, new_value)
        repairs.append(
            Repair(
                cell_key=key,
                label=cell.label,
                old_value=cell.value,
                new_value=new_value,
                source=cell.source,
                rationale=rationale,
                plausibility=plausibility,
            )
        )
        cost += _blame_cost(cell)
    return Diagnosis(repairs=repairs, blame_cost=cost)


def apply_repairs(cells: dict[str, Cell], repairs: list[Repair]) -> dict[str, Cell]:
    patched = {
        key: Cell(
            key=c.key,
            value=c.value,
            label=c.label,
            source=c.source,
            locked=c.locked,
            confidence=c.confidence,
        )
        for key, c in cells.items()
    }
    for repair in repairs:
        patched[repair.cell_key].value = repair.new_value
    return patched


def _blame_cost(cell: Cell) -> float:
    return _MIN_BLAME + max(0.0, min(1.0, cell.confidence))


def _big_m(cells: dict[str, Cell], violations: list[Violation]) -> int:
    """A correction never needs to exceed the largest thing in play."""
    largest_residual = max(abs(v.residual) for v in violations)
    largest_value = max((abs(c.value) for c in cells.values()), default=Decimal(0))
    return int((largest_residual + largest_value) * SCALE) + 1


def _slug(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z]+", "_", text)


# --- Explaining a repair to the accountant sitting in front of the screen ----

# Digit pairs that OCR engines genuinely confuse on 150-300 DPI scans. Used to
# rank diagnoses, never to make one up.
_CONFUSABLE = [{"0", "8"}, {"0", "6"}, {"1", "7"}, {"3", "8"}, {"5", "6"}, {"5", "8"}, {"4", "9"}]


def explain(old: Decimal, new: Decimal) -> tuple[str, float]:
    """Describe a correction in the vocabulary of a scanning error.

    Returns the description and a plausibility in [0, 1]. A repair matching a
    single misread character is far more credible than one that invents an
    arbitrary number, and the reviewer deserves to be told which they have.
    """
    if old == new:
        return "", 1.0
    if old == -new:
        return "sign flipped -- a parenthetical negative was probably missed", 0.9

    old_digits = _digits(old)
    new_digits = _digits(new)

    if len(old_digits) == len(new_digits):
        differing = [i for i, (a, b) in enumerate(zip(old_digits, new_digits)) if a != b]
        if len(differing) == 1:
            i = differing[0]
            was, now = old_digits[i], new_digits[i]
            if {was, now} in _CONFUSABLE:
                return f"single digit {was} -> {now}, a commonly confused pair", 0.95
            return f"single digit {was} -> {now}", 0.8
        if len(differing) == 2 and sorted(old_digits) == sorted(new_digits):
            return "two adjacent digits transposed", 0.75
    if len(new_digits) == len(old_digits) + 1:
        return "a digit appears to have been dropped during extraction", 0.6
    if len(new_digits) + 1 == len(old_digits):
        return "an extra digit appears to have been introduced", 0.6
    if old and new and abs(new / old) in (Decimal(10), Decimal("0.1"), Decimal(100)):
        return "decimal point misplaced", 0.7
    return "no single-character explanation; re-read the source scan", 0.15


def _digits(value: Decimal) -> str:
    return re.sub(r"\D", "", format(abs(value), "f"))
