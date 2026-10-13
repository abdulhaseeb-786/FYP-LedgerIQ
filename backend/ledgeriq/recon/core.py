"""The matching engine behind Modules 4 and 6.

Bank reconciliation and three-way invoice matching are the same problem. Both
take two (or three) lists of records that ought to correspond, where the
correspondence is neither given nor one-to-one, and both have to choose the
assignment that best explains the evidence. Writing them twice would be writing
the hard part twice.

Why this needs an optimiser rather than a greedy pass: taking the best match
for each item in turn is not optimal and is not even stable. If a 50,000 cash
book receipt can pair with either of two 50,000 bank credits, the greedy choice
is arbitrary, and the wrong one strands the other bank credit against a payment
it should never have matched. Deciding all the pairs together is what avoids
that.

Why it is a set-packing model rather than a plain assignment problem: real
reconciliation is not one-to-one. A single bank lodgement covers four
customer receipts; one delivery is invoiced across two documents. Groups of
records that sum to a counterpart are therefore candidates in their own right,
and the model picks a set of pairings and groupings that uses each record at
most once. That constraint structure is exactly set packing, which is why a
polynomial assignment algorithm is not sufficient here.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import pulp

from ..errors import SolverFailed
from ..limits import LIMITS
from ..money import ZERO, quantise, total

SCALE = 1000  # objective weights are integers; scores are scored in millis

# Groups larger than this are combinatorially expensive and, in practice,
# describe a reconciliation nobody would accept without looking anyway.
MAX_GROUP_SIZE = 4

# A target that can be assembled a dozen different ways is a coincidence, not a
# match. Enumerating more of them makes the model larger and the answer worse.
MAX_GROUPS_PER_TARGET = 12

# A hard ceiling on the subset-sum walk per target, so a pathological input
# costs a bounded amount of time rather than an unbounded one.
GROUP_SEARCH_BUDGET = 20_000

# And a ceiling on the whole build. A per-target budget bounds each search but
# not the run: a thousand bank lines is nineteen hundred searches, so a twenty
# thousand node ceiling on each is a thirty-eight million node ceiling overall.
# That arithmetic is what a twenty second reconciliation was made of.
#
# Two million holds the largest inputs the product accepts to about a second.
# Raising it buys a little more recall on one-to-many matching and costs time
# proportionally; lowering it is felt first as groupings going unfound on a
# large file, not as anything wrong on an ordinary one, because an ordinary
# reconciliation never comes close to spending it.
TOTAL_GROUP_SEARCH_BUDGET = 2_000_000


@dataclass(frozen=True, slots=True)
class Entry:
    """One record on either side of a reconciliation."""

    ref: str
    amount: Decimal
    when: date | None = None
    description: str = ""
    meta: dict = field(default_factory=dict, compare=False)

    def __str__(self) -> str:
        return f"{self.ref} {self.amount} {self.description}".strip()


@dataclass(frozen=True, slots=True)
class Match:
    """A selected correspondence: one entry on the left, one or more on the right."""

    left: tuple[str, ...]
    right: tuple[str, ...]
    score: float
    reasons: tuple[str, ...] = ()

    @property
    def is_split(self) -> bool:
        return len(self.left) > 1 or len(self.right) > 1


@dataclass(slots=True)
class Matching:
    matches: list[Match] = field(default_factory=list)
    unmatched_left: list[Entry] = field(default_factory=list)
    unmatched_right: list[Entry] = field(default_factory=list)
    status: str = "solved"

    @property
    def matched_left(self) -> set[str]:
        return {ref for match in self.matches for ref in match.left}

    @property
    def matched_right(self) -> set[str]:
        return {ref for match in self.matches for ref in match.right}

    def for_left(self, ref: str) -> Match | None:
        return next((m for m in self.matches if ref in m.left), None)

    @property
    def splits(self) -> list[Match]:
        return [m for m in self.matches if m.is_split]


@dataclass(slots=True)
class _Pool:
    """One side's entries of a single sign, largest first.

    Built once per side. The search needs the same descending order for every
    target it looks for, and re-deriving it per target -- a filter and a sort
    over every entry, nineteen hundred times on a year of bank activity -- cost
    more than the search it was preparing for.
    """

    indices: list[int]
    amounts: list[Decimal]
    running: list[Decimal]
    negated: list[Decimal]
    dates: list[date | None]

    @classmethod
    def of(cls, entries: list[Entry], positive: bool) -> _Pool:
        ordered = sorted(
            (
                (abs(entry.amount), index)
                for index, entry in enumerate(entries)
                # Same sign as the target: a receipt is never part of a payment.
                if entry.amount and (entry.amount > 0) == positive
            ),
            key=lambda pair: -pair[0],
        )
        amounts = [amount for amount, _ in ordered]
        indices = [index for _, index in ordered]

        running = [ZERO] * (len(amounts) + 1)
        for index, amount in enumerate(amounts):
            running[index + 1] = running[index] + amount

        return cls(
            indices=indices,
            amounts=amounts,
            running=running,
            # Ascending, purely so bisect can find where the amounts small
            # enough to be in the group begin.
            negated=[-amount for amount in amounts],
            dates=[entries[index].when for index in indices],
        )

    def from_size(self, limit: Decimal) -> int:
        """The first position holding an amount that could fit inside ``limit``."""
        return bisect_left(self.negated, -limit)


@dataclass(slots=True)
class _Budget:
    """Work still available to the subset-sum search.

    Shared across a whole build so the run has a ceiling, not just each search
    within it. Exhausting it costs recall on the largest inputs -- some genuine
    groupings go unfound -- which is the right trade against a reconciliation
    that appears to hang.
    """

    remaining: int

    def spend(self, nodes: int = 1) -> bool:
        self.remaining -= nodes
        return self.remaining > 0


@dataclass(frozen=True, slots=True)
class Candidate:
    left: tuple[int, ...]
    right: tuple[int, ...]
    score: float
    reasons: tuple[str, ...] = ()


def solve(
    left: list[Entry],
    right: list[Entry],
    candidates: list[Candidate],
    *,
    time_limit: float = LIMITS.reconciliation_seconds,
) -> Matching:
    """Choose the highest scoring set of candidates that uses each entry once."""
    if not candidates:
        return Matching(unmatched_left=list(left), unmatched_right=list(right))

    problem = pulp.LpProblem("reconciliation", pulp.LpMaximize)
    chosen = [pulp.LpVariable(f"m_{i}", cat="Binary") for i in range(len(candidates))]

    # One pass over the candidates to find which touch each entry. Scanning the
    # whole candidate list once per entry instead is quadratic, and on a year of
    # bank activity that is the model taking longer to write down than to solve.
    touching_left: dict[int, list] = {}
    touching_right: dict[int, list] = {}
    for candidate, variable in zip(candidates, chosen):
        for index in candidate.left:
            touching_left.setdefault(index, []).append(variable)
        for index in candidate.right:
            touching_right.setdefault(index, []).append(variable)

    for index in sorted(touching_left):
        problem += pulp.lpSum(touching_left[index]) <= 1, f"left_{index}"

    for index in sorted(touching_right):
        problem += pulp.lpSum(touching_right[index]) <= 1, f"right_{index}"

    problem += pulp.lpSum(
        int(candidate.score * SCALE) * variable
        for candidate, variable in zip(candidates, chosen)
    )
    try:
        problem.solve(pulp.PULP_CBC_CMD(msg=False, timeLimit=time_limit))
    except pulp.PulpSolverError as exc:
        # The bundled solver could not be executed. Reported as a dependency
        # problem with a code support can act on, rather than as a traceback.
        raise SolverFailed("reconciliation", str(exc)[:200]) from exc

    status = pulp.LpStatus[problem.status]
    result = Matching(status="solved" if status == "Optimal" else status.lower())
    if status != "Optimal":
        result.unmatched_left = list(left)
        result.unmatched_right = list(right)
        return result

    for candidate, variable in zip(candidates, chosen):
        if (variable.value() or 0) < 0.5:
            continue
        result.matches.append(
            Match(
                left=tuple(left[i].ref for i in candidate.left),
                right=tuple(right[i].ref for i in candidate.right),
                score=candidate.score,
                reasons=candidate.reasons,
            )
        )

    matched_left, matched_right = result.matched_left, result.matched_right
    result.unmatched_left = [e for e in left if e.ref not in matched_left]
    result.unmatched_right = [e for e in right if e.ref not in matched_right]
    return result


def build_candidates(
    left: list[Entry],
    right: list[Entry],
    score: callable,
    *,
    threshold: float = 0.5,
    allow_splits: bool = True,
    amount_tolerance: Decimal = ZERO,
    max_group: int = MAX_GROUP_SIZE,
    amounts_must_agree: bool = False,
    group_window_days: int | None = None,
) -> list[Candidate]:
    """Enumerate plausible pairings, including one-to-many groupings.

    ``score`` takes a list of left entries and a list of right entries and
    returns ``(value, reasons)``, or ``None`` where the pairing is not worth
    considering. It is symmetric on purpose: a cost function written from one
    side's point of view cannot score a group on the other side, which is how
    one-to-many matches quietly stop being generated. Only candidates above
    ``threshold`` reach the solver, which keeps the model interactive.

    Grouping runs in *both* directions. One bank credit covering four customer
    receipts and one cash book payment settled by two bank debits are both
    everyday occurrences, and generating groups on only one side silently
    fails to reconcile half of them.

    ``amounts_must_agree`` says the cost function refuses outright any pairing
    whose amounts differ by more than ``amount_tolerance`` -- true of bank
    reconciliation, false of three-way matching, where a quantity difference is
    the very thing being measured. Where it holds, the pairs worth scoring are
    found by binary search rather than by scoring every pair and discarding
    almost all of them.

    ``group_window_days`` says the same of dates, and keeps the group search
    from assembling groups the cost function will refuse on sight. Both exist
    because a precondition the cost function enforces is cheaper to respect
    while generating candidates than to discover once they exist.
    """
    candidates: list[Candidate] = []

    def consider(lefts: tuple[int, ...], rights: tuple[int, ...]) -> bool:
        """Returns False once the model is as large as it is allowed to get."""
        if len(candidates) >= LIMITS.max_candidates:
            return False
        scored = score([left[i] for i in lefts], [right[j] for j in rights])
        if scored and scored[0] >= threshold:
            candidates.append(Candidate(lefts, rights, scored[0], tuple(scored[1])))
        return True

    pairs = (
        _agreeing_pairs(left, right, amount_tolerance)
        if amounts_must_agree
        else ((i, j) for i in range(len(left)) for j in range(len(right)))
    )
    for i, j in pairs:
        if not consider((i,), (j,)):
            return candidates

    if not allow_splits:
        return candidates

    # One budget for the whole build, spent by whichever searches need it, and
    # one prepared pool per side and sign rather than one per target.
    budget = _Budget(TOTAL_GROUP_SEARCH_BUDGET)
    right_pool = {sign: _Pool.of(right, sign) for sign in (True, False)}
    left_pool = {sign: _Pool.of(left, sign) for sign in (True, False)}

    for i, one in enumerate(left):
        pool = right_pool[one.amount > 0]
        for group in _summing_groups(
            one.amount,
            pool,
            amount_tolerance,
            max_group,
            budget=budget,
            when=one.when,
            window_days=group_window_days,
        ):
            if not consider((i,), tuple(group)):
                return candidates

    for j, other in enumerate(right):
        pool = left_pool[other.amount > 0]
        for group in _summing_groups(
            other.amount,
            pool,
            amount_tolerance,
            max_group,
            budget=budget,
            when=other.when,
            window_days=group_window_days,
        ):
            if not consider(tuple(group), (j,)):
                return candidates

    return candidates


def _agreeing_pairs(left: list[Entry], right: list[Entry], tolerance: Decimal):
    """Index the pairs whose amounts already agree, in the original order.

    Where the cost function rejects any pairing whose amounts differ, scoring
    every pair to reject almost all of them is a million calls to answer what a
    sorted list answers with two binary searches.
    """
    order = sorted(range(len(right)), key=lambda j: right[j].amount)
    amounts = [right[j].amount for j in order]

    for i, entry in enumerate(left):
        low = bisect_left(amounts, entry.amount - tolerance)
        high = bisect_right(amounts, entry.amount + tolerance)
        # Back into input order, so the candidate list does not depend on how
        # the entries happened to sort by value.
        for j in sorted(order[low:high]):
            yield i, j


def _summing_groups(
    target: Decimal,
    pool: _Pool,
    tolerance: Decimal,
    max_group: int,
    *,
    max_groups: int = MAX_GROUPS_PER_TARGET,
    budget: _Budget | None = None,
    when: date | None = None,
    window_days: int | None = None,
):
    """Subsets of ``pool`` whose amounts sum to ``target``.

    This is subset-sum, and the obvious implementation -- every combination of
    every size -- is a trap. On a month of bank activity with a thousand lines
    it is C(1000, 4), which is ten billion tuples: the reconciliation appears
    to hang and there is nothing in the logs to say why.

    Instead, walk the pool's descending order depth-first under three prunes.

    Any entry larger than what remains cannot be in the group. Any branch whose
    *largest permitted* continuation still falls short is dead -- and that is
    the bound that matters, because a group holds at most ``max_group`` items,
    so what a branch can still reach is the sum of the next few largest amounts
    and not the sum of the whole tail. Bounding by the tail total was the
    original mistake: on nine hundred entries the tail is always large enough,
    so the prune never fired and every hopeless search ran to its node budget.
    Equal amounts are deliberately *not* collapsed into one. Twenty identical
    standing orders make a grouping twenty different ways, and to a set-packing
    solver those are not interchangeable: which two a target consumes decides
    what is left for the next one. Offering only the first would reconcile one
    line and strand the rest.

    Where a window is given, entries outside it are not walked at all. A group
    the cost function will reject on its dates is worth no less work than one
    it will reject on its amounts, and generating it twice over -- once to
    build it, once to score it away -- spent the budget that the groups worth
    finding needed.

    Both a solution cap and a node budget are applied. A target that can be
    made up a hundred different ways is not a match, it is a coincidence, and
    enumerating all hundred helps nobody.
    """
    if not target:
        return

    amounts = pool.amounts
    running = pool.running
    count = len(amounts)
    first = pool.from_size(abs(target) + tolerance)
    if count - first < 2:
        return

    # Both ceilings apply: one target may not consume the whole build's
    # allowance, and the build may not spend unboundedly across its targets.
    budget = budget or _Budget(GROUP_SEARCH_BUDGET)
    ceiling = min(GROUP_SEARCH_BUDGET, budget.remaining)
    if ceiling <= 0:
        return

    dates = pool.dates
    windowed = when is not None and window_days is not None
    found = 0
    spent = 0
    chosen: list[int] = []

    def walk(start: int, remaining: Decimal, depth: int):
        # Everything this loop touches is a local or a plain list index. It runs
        # tens of thousands of times in a reconciliation, and an attribute
        # lookup in it is not free.
        nonlocal found, spent
        slots = max_group - depth
        floor = remaining - tolerance

        for position in range(start, count):
            spent += 1
            if spent >= ceiling:
                return

            if windowed:
                on = dates[position]
                # An undated entry is not evidence against the grouping, so it
                # stays in, matching how within_days reads a missing date.
                if on is not None and abs((on - when).days) > window_days:
                    continue

            amount = amounts[position]
            # Sorted descending, so once one is too big the rest are too.
            if amount > remaining + tolerance:
                continue
            # The most this branch may still take is the next `slots` amounts,
            # not the whole tail.
            reach = position + slots
            if running[reach if reach < count else count] - running[position] < floor:
                return

            rest = remaining - amount
            chosen.append(position)
            if -tolerance <= rest <= tolerance and len(chosen) >= 2:
                found += 1
                yield tuple(sorted(pool.indices[taken] for taken in chosen))
            elif slots > 1:
                yield from walk(position + 1, rest, depth + 1)
            chosen.pop()

            if found >= max_groups:
                return

    # depth is how many have been chosen, so the first level may still take the
    # full max_group -- starting it at one silently capped groups a size short.
    try:
        yield from walk(first, abs(target), 0)
    finally:
        # Charged even when the caller stops consuming early, or an abandoned
        # search leaks its whole allowance back into the build.
        budget.remaining -= spent


def within_days(one: Entry, other: Entry, window: int) -> bool:
    if one.when is None or other.when is None:
        return True
    return abs((one.when - other.when).days) <= window


def amount_gap(target: Decimal, entries: list[Entry]) -> Decimal:
    return quantise(total(entry.amount for entry in entries) - target)
