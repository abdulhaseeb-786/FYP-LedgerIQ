"""Module 2 -- the adjusting entry engine.

Adjustments are not independent. Workers' profit participation is five percent
of profit *before* tax, and the tax provision is levied on profit *after* that
participation charge. Compute them in the wrong order and both numbers are
wrong, which is exactly the failure mode of preparing them across separate
spreadsheet tabs.

So the adjustments form a directed acyclic graph: each declares what it needs,
the engine topologically sorts them, and every adjustment sees a working set
that already reflects everything upstream of it. A cycle is a bug in the rule
definitions and is reported as one rather than iterated to a fixed point.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Protocol, runtime_checkable

import networkx as nx

from ..coa.taxonomy import Taxonomy
from ..ledger import (
    Account,
    Element,
    JournalEntry,
    JournalLine,
    Side,
    TrialBalance,
    TrialBalanceLine,
)
from ..money import ZERO, quantise, total


@dataclass(frozen=True, slots=True)
class Posting:
    """One leg of an adjustment, addressed by statutory line rather than by
    the client's account code -- the adjustment does not know, and should not
    know, what the client called its depreciation account."""

    account_code: str
    account_name: str
    line_code: str
    side: Side
    amount: Decimal


@dataclass(frozen=True, slots=True)
class Draft:
    """What an adjustment returns: postings plus the arithmetic behind them."""

    narration: str
    postings: tuple[Posting, ...]
    workings: str = ""

    @property
    def is_empty(self) -> bool:
        return not self.postings or all(p.amount == 0 for p in self.postings)


@runtime_checkable
class Adjustment(Protocol):
    ref: str
    title: str
    depends_on: tuple[str, ...]

    def build(self, working: WorkingSet) -> Draft | None: ...


class WorkingSet:
    """The trial balance as it stands part-way through the adjustment run.

    Adjustments query this rather than the raw trial balance, which is what
    makes the dependency ordering meaningful.
    """

    def __init__(self, trial_balance: TrialBalance, taxonomy: Taxonomy):
        self.taxonomy = taxonomy
        self.period_label = trial_balance.period_label
        self._lines: dict[str, TrialBalanceLine] = {
            line.account.code: line for line in trial_balance.copy().postable
        }

    def balance(self, account_code: str) -> Decimal:
        line = self._lines.get(account_code)
        return line.balance if line else ZERO

    def line_total(self, line_code: str) -> Decimal:
        return total(
            line.balance for line in self._lines.values() if line.account.line_code == line_code
        )

    def element_total(self, element: Element) -> Decimal:
        return total(
            line.balance for line in self._lines.values() if line.account.element is element
        )

    @property
    def profit_before_tax(self) -> Decimal:
        """Signed convention: expenses are positive, income negative, so profit
        is the negative of the profit and loss total."""
        profit_and_loss = total(
            line.balance
            for line in self._lines.values()
            if line.account.element in (Element.INCOME, Element.EXPENSE)
            and line.account.line_code != "PL.TAXATION"
        )
        return quantise(-profit_and_loss)

    def apply(self, entry: JournalEntry, postings: tuple[Posting, ...]) -> None:
        for posting, journal_line in zip(postings, entry.lines):
            self._ensure(posting)
            self._lines[posting.account_code].balance = quantise(
                self._lines[posting.account_code].balance + journal_line.signed
            )

    def _ensure(self, posting: Posting) -> None:
        if posting.account_code in self._lines:
            return
        line = self.taxonomy[posting.line_code]
        self._lines[posting.account_code] = TrialBalanceLine(
            account=Account(
                code=posting.account_code,
                name=posting.account_name,
                element=line.element,
                line_code=line.code,
                confidence=1.0,
                classified_by="adjustment",
            ),
            balance=ZERO,
        )

    def to_trial_balance(self) -> TrialBalance:
        ordered = sorted(self._lines.values(), key=lambda line: line.account.code)
        return TrialBalance(
            period_label=self.period_label,
            lines=[replace(line) for line in ordered],
        )


@dataclass(slots=True)
class AdjustmentRun:
    entries: list[JournalEntry] = field(default_factory=list)
    order: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    adjusted: TrialBalance | None = None

    @property
    def total_adjustments(self) -> Decimal:
        return total(entry.amount for entry in self.entries)

    def entry(self, ref: str) -> JournalEntry | None:
        return next((e for e in self.entries if e.ref == ref), None)


def run(
    trial_balance: TrialBalance,
    adjustments: list[Adjustment],
    taxonomy: Taxonomy,
    *,
    posting_date: str = "",
) -> AdjustmentRun:
    """Post every adjustment in dependency order and return the adjusted balance."""
    ordered = topological_order(adjustments)
    by_ref = {a.ref: a for a in adjustments}

    working = WorkingSet(trial_balance, taxonomy)
    result = AdjustmentRun(order=ordered)

    for ref in ordered:
        adjustment = by_ref[ref]
        draft = adjustment.build(working)
        if draft is None or draft.is_empty:
            result.skipped.append(ref)
            continue

        entry = JournalEntry(
            ref=ref,
            date=posting_date or trial_balance.period_label,
            narration=draft.narration,
            lines=tuple(
                JournalLine(p.account_code, p.side, p.amount, p.account_name)
                for p in draft.postings
            ),
            source_module="adjustments",
            workings=draft.workings,
        )
        working.apply(entry, draft.postings)
        result.entries.append(entry)

    result.adjusted = working.to_trial_balance()
    return result


def topological_order(adjustments: list[Adjustment]) -> list[str]:
    """Order the run so every adjustment sees its prerequisites already posted.

    ``depends_on`` is an ordering constraint, not a requirement: a client with
    no fixed asset register simply has no depreciation adjustment, and the
    participation fund still has to run after whatever charges do exist. Absent
    references are therefore dropped rather than rejected.
    """
    graph = nx.DiGraph()
    refs = {a.ref for a in adjustments}
    for adjustment in adjustments:
        graph.add_node(adjustment.ref)
        for dependency in adjustment.depends_on:
            if dependency in refs:
                graph.add_edge(dependency, adjustment.ref)

    try:
        # Lexicographic so the same set of adjustments always posts in the same
        # order; audit trails that reshuffle between runs are not audit trails.
        return list(nx.lexicographical_topological_sort(graph))
    except nx.NetworkXUnfeasible as exc:
        cycle = nx.find_cycle(graph)
        path = " -> ".join(node for node, _ in cycle)
        raise ValueError(f"adjustment dependencies form a cycle: {path}") from exc
