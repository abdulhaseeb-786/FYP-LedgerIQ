"""Module 1 -- Chart of Accounts normaliser.

Takes a client's own trial balance and tags every account with the statutory
reporting line it belongs to. Three things happen, in order:

1. Each account name is matched against the taxonomy (lexical + semantic).
2. Balance polarity is applied. This is the step commercial extractors skip and
   it is not cosmetic: a bank account in credit is an overdraft and belongs in
   current liabilities. Getting it wrong overstates both sides of the balance
   sheet and breaks the current ratio.
3. Accounts the matcher was unsure about get a second look, using the element
   distribution of the account codes the matcher *was* sure about. Charts are
   internally consistent -- if 1010 and 1020 are assets then 1035 almost
   certainly is too -- and that is free signal nobody has to configure.

Anything still below threshold is left unclassified and surfaced for review.
Guessing here is worse than admitting ignorance: a misfiled account is a
misstated financial statement that balances perfectly and hides the error.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace

from ..ledger import Element, Side, TrialBalance, TrialBalanceLine
from .matcher import Candidate, Matcher, build_matcher
from .taxonomy import ReportingLine, Taxonomy, load

# Below this the match is not trusted without help from the code-prefix prior.
#
# The default, for a caller that supplies no matcher of its own. The real
# figure comes from the matcher actually in use -- see `accept_threshold` in
# matcher.py, and `_accept_for` below.
ACCEPT_THRESHOLD = 0.62
# Above this an account becomes an anchor for the prefix prior.
ANCHOR_THRESHOLD = 0.78
# How much the prefix prior can lift a candidate. Deliberately small: it breaks
# ties, it does not overrule the text.
PREFIX_BONUS = 0.12

_CODE_PREFIX = re.compile(r"^([A-Za-z]*\d{1,2})")


@dataclass(slots=True)
class Decision:
    """Why one account ended up where it did. Rendered in the review panel."""

    account_code: str
    account_name: str
    line_code: str | None
    confidence: float
    method: str
    alternatives: list[Candidate] = field(default_factory=list)
    polarity_note: str = ""
    prefix_assisted: bool = False

    @property
    def needs_review(self) -> bool:
        return self.line_code is None or self.confidence < ANCHOR_THRESHOLD


@dataclass(slots=True)
class NormalisationResult:
    trial_balance: TrialBalance
    decisions: list[Decision]
    taxonomy: Taxonomy

    @property
    def unresolved(self) -> list[Decision]:
        return [d for d in self.decisions if d.line_code is None]

    @property
    def for_review(self) -> list[Decision]:
        return [d for d in self.decisions if d.needs_review]

    @property
    def reclassified(self) -> list[Decision]:
        return [d for d in self.decisions if d.polarity_note]

    @property
    def coverage(self) -> float:
        postable = [d for d in self.decisions if d.line_code is not None]
        return len(postable) / len(self.decisions) if self.decisions else 0.0


def normalise(
    trial_balance: TrialBalance,
    *,
    taxonomy: Taxonomy | None = None,
    matcher: Matcher | None = None,
) -> NormalisationResult:
    taxonomy = taxonomy or load()
    matcher = matcher or build_matcher(taxonomy)

    ranked = {
        line.account.code: matcher.rank(line.account.name, top_k=4)
        for line in trial_balance.postable
    }
    prior = _prefix_prior(trial_balance, ranked)
    accept = getattr(matcher, "accept_threshold", ACCEPT_THRESHOLD)

    out = trial_balance.copy()
    decisions: list[Decision] = []

    for line in out.lines:
        if line.is_subtotal:
            continue
        decision = _decide(line, ranked[line.account.code], prior, taxonomy, accept)
        decisions.append(decision)
        if decision.line_code is None:
            continue
        target = taxonomy[decision.line_code]
        line.account = replace(
            line.account,
            element=target.element,
            line_code=target.code,
            confidence=decision.confidence,
            classified_by=decision.method,
        )

    return NormalisationResult(trial_balance=out, decisions=decisions, taxonomy=taxonomy)


def _decide(
    line: TrialBalanceLine,
    candidates: list[Candidate],
    prior: dict[str, Element],
    taxonomy: Taxonomy,
    accept: float = ACCEPT_THRESHOLD,
) -> Decision:
    account = line.account
    base = Decision(
        account_code=account.code,
        account_name=account.name,
        line_code=None,
        confidence=0.0,
        method="unmatched",
        alternatives=candidates[:3],
    )
    if not candidates:
        return base

    expected = prior.get(_prefix(account.code))
    scored = [
        (c, c.score + PREFIX_BONUS if expected and c.line.element is expected else c.score)
        for c in candidates
    ]
    scored.sort(key=lambda pair: pair[1], reverse=True)
    winner, adjusted = scored[0]

    if adjusted < accept:
        return base

    chosen, note = _apply_polarity(winner.line, line, taxonomy)
    return Decision(
        account_code=account.code,
        account_name=account.name,
        line_code=chosen.code,
        confidence=min(adjusted, 1.0),
        method=winner.method,
        alternatives=[c for c, _ in scored[1:4]],
        polarity_note=note,
        prefix_assisted=adjusted > winner.score,
    )


def _apply_polarity(
    target: ReportingLine, line: TrialBalanceLine, taxonomy: Taxonomy
) -> tuple[ReportingLine, str]:
    """Move an account when its balance sits on the wrong side.

    Only fires where the taxonomy names an explicit destination. A credit
    balance on an expense account is an error to report, not a reclassification
    to invent.
    """
    if line.balance == 0 or line.side is target.expected_side:
        return target, ""

    if not target.flip_to:
        return target, ""

    destination = taxonomy[target.flip_to]
    side = "credit" if line.side is Side.CREDIT else "debit"
    return destination, (
        f"{side} balance on {target.name.lower()}; reclassified to {destination.name}"
    )


def _prefix_prior(
    trial_balance: TrialBalance, ranked: dict[str, list[Candidate]]
) -> dict[str, Element]:
    """Learn element-by-code-prefix from the accounts the matcher was sure about."""
    votes: dict[str, Counter] = defaultdict(Counter)
    for line in trial_balance.postable:
        candidates = ranked.get(line.account.code) or []
        if candidates and candidates[0].score >= ANCHOR_THRESHOLD:
            votes[_prefix(line.account.code)][candidates[0].line.element] += 1

    prior: dict[str, Element] = {}
    for prefix, counter in votes.items():
        (element, count), *rest = counter.most_common()
        runner_up = rest[0][1] if rest else 0
        # A split prefix tells us nothing; only commit when the block is clean.
        if count >= 2 and count > runner_up:
            prior[prefix] = element
    return prior


def _prefix(code: str) -> str:
    match = _CODE_PREFIX.match(code.strip())
    return match.group(1).upper() if match else ""
