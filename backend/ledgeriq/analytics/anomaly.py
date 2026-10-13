"""Journal entry testing under ISA 240.

ISA 240 requires the auditor to test journal entries for evidence of management
override. The characteristics that matter are well known -- entries posted at
the period end, entries in round thousands, entries posted outside business
hours or at weekends, entries by users who do not normally post, entries with
no narration -- and each is a rule that can be written down.

An Isolation Forest is layered on top of those rules rather than instead of
them, and the distinction matters. The rules find what is already known to be
suspicious and can be explained to a client. The forest finds entries that are
unusual *for this ledger* in combinations nobody thought to write a rule for,
which is where it earns its place; but it produces a score, not a reason, so an
entry is always reported with the rules it triggered alongside its score.

An entry is never called fraudulent. It is ranked for attention.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

import numpy as np
from sklearn.ensemble import IsolationForest

from ..money import ZERO, quantise

# Round-number postings are the classic estimate-and-adjust signature.
ROUND_TO = (Decimal(1000), Decimal(10000), Decimal(100000))

# Entries within this many days of the reporting date get extra scrutiny.
PERIOD_END_WINDOW = 5

BUSINESS_HOURS = range(8, 20)

# "This user rarely posts" needs a population to be rare within. On a handful
# of entries every user looks rare, which is a flag that says nothing.
MINIMUM_POPULATION_FOR_USER_RULE = 30

# Proportion of the population the forest is told to treat as outlying. Kept
# low deliberately: a flag list nobody can work through is not a control.
CONTAMINATION = 0.03

RANDOM_STATE = 20250630


class Flag(enum.StrEnum):
    ROUND_AMOUNT = "posted in a round amount"
    PERIOD_END = "posted close to the reporting date"
    WEEKEND = "posted at a weekend"
    OUT_OF_HOURS = "posted outside business hours"
    NO_NARRATION = "posted without a narration"
    RARE_USER = "posted by a user who rarely posts"
    BACKDATED = "posted after the date it bears"
    LARGE = "unusually large for this ledger"


@dataclass(frozen=True, slots=True)
class LedgerEntry:
    """One journal line as it appears in the general ledger extract."""

    ref: str
    posted_at: datetime
    effective_date: date
    account_code: str
    amount: Decimal
    user: str = ""
    narration: str = ""
    source: str = ""  # the sub-system it came from, where the ledger records one


@dataclass(slots=True)
class RiskEntry:
    entry: LedgerEntry
    flags: list[Flag] = field(default_factory=list)
    anomaly_score: float = 0.0

    @property
    def rule_score(self) -> int:
        return len(self.flags)

    @property
    def risk(self) -> float:
        """Rules and model combined, rules weighted higher.

        A model score alone cannot be put in front of a client; a rule hit can.
        So the ranking leads with explicable risk and uses the model to order
        entries the rules score equally.
        """
        return self.rule_score + min(max(self.anomaly_score, 0.0), 1.0)

    @property
    def explanation(self) -> str:
        if not self.flags:
            return "no rule triggered; flagged by the model as unusual for this ledger"
        return "; ".join(flag.value for flag in self.flags)


@dataclass(slots=True)
class RiskReport:
    entries: list[RiskEntry] = field(default_factory=list)
    population: int = 0
    model_used: bool = False
    note: str = ""

    @property
    def flagged(self) -> list[RiskEntry]:
        return [entry for entry in self.entries if entry.flags or entry.anomaly_score > 0]

    def top(self, count: int = 25) -> list[RiskEntry]:
        return sorted(self.flagged, key=lambda entry: -entry.risk)[:count]

    @property
    def by_flag(self) -> dict[Flag, int]:
        counts: dict[Flag, int] = {}
        for entry in self.entries:
            for flag in entry.flags:
                counts[flag] = counts.get(flag, 0) + 1
        return counts


def review(
    entries: list[LedgerEntry],
    *,
    period_end: date,
    contamination: float = CONTAMINATION,
    use_model: bool = True,
) -> RiskReport:
    report = RiskReport(population=len(entries))
    if not entries:
        report.note = "no journal entries supplied"
        return report

    amounts = [abs(entry.amount) for entry in entries]
    large = _large_threshold(amounts)
    user_counts = _counts(entry.user for entry in entries)
    rare = (
        max(len(entries) * 0.01, 2)
        if len(entries) >= MINIMUM_POPULATION_FOR_USER_RULE
        else 0
    )

    report.entries = [
        RiskEntry(entry=entry, flags=_flags(entry, period_end, large, user_counts, rare))
        for entry in entries
    ]

    # The forest needs enough rows to have a notion of normal. Below that the
    # rules stand on their own rather than being dressed up with a score.
    if use_model and len(entries) >= 50:
        _score(report, contamination)
        report.model_used = True
    elif use_model:
        report.note = (
            f"{len(entries)} entries is too few to model; rule-based flags only"
        )

    return report


def _flags(
    entry: LedgerEntry,
    period_end: date,
    large: Decimal,
    user_counts: dict[str, int],
    rare_threshold: float,
) -> list[Flag]:
    flags = []
    amount = abs(entry.amount)

    if amount and any(amount % step == 0 for step in ROUND_TO):
        flags.append(Flag.ROUND_AMOUNT)
    if 0 <= (period_end - entry.effective_date).days <= PERIOD_END_WINDOW:
        flags.append(Flag.PERIOD_END)
    if entry.posted_at.weekday() >= 5:
        flags.append(Flag.WEEKEND)
    if entry.posted_at.hour not in BUSINESS_HOURS:
        flags.append(Flag.OUT_OF_HOURS)
    if not entry.narration.strip():
        flags.append(Flag.NO_NARRATION)
    if rare_threshold and entry.user and user_counts.get(entry.user, 0) <= rare_threshold:
        flags.append(Flag.RARE_USER)
    if (entry.posted_at.date() - entry.effective_date).days > PERIOD_END_WINDOW:
        flags.append(Flag.BACKDATED)
    if large and amount >= large:
        flags.append(Flag.LARGE)

    return flags


def _score(report: RiskReport, contamination: float) -> None:
    features = np.array([_features(risk.entry) for risk in report.entries], dtype=float)
    forest = IsolationForest(
        contamination=contamination, random_state=RANDOM_STATE, n_estimators=200
    )
    forest.fit(features)

    # decision_function is positive for inliers; negate so that higher means
    # more unusual, and clamp at zero so inliers contribute nothing.
    raw = -forest.decision_function(features)
    spread = float(raw.max() - raw.min()) or 1.0
    for risk, value in zip(report.entries, raw):
        risk.anomaly_score = max(float(value - raw.min()) / spread, 0.0) if value > 0 else 0.0


def _features(entry: LedgerEntry) -> list[float]:
    """Numeric shape of an entry.

    The amount is logged because ledger amounts span several orders of
    magnitude, and an untransformed column would let the largest entries
    dominate every split in the forest.
    """
    amount = float(abs(entry.amount))
    return [
        np.log10(amount + 1),
        float(amount % 1000 == 0),
        float(entry.posted_at.weekday()),
        float(entry.posted_at.hour),
        float((entry.posted_at.date() - entry.effective_date).days),
        float(len(entry.narration)),
        float(entry.effective_date.day),
        float(entry.effective_date.month),
    ]


def _large_threshold(amounts: list[Decimal]) -> Decimal:
    """Three standard deviations above the mean, in the ledger's own terms."""
    if len(amounts) < 10:
        return ZERO
    values = np.array([float(amount) for amount in amounts])
    return quantise(Decimal(str(values.mean() + 3 * values.std())))


def _counts(values) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return counts
