"""Module 3 -- statutory statement compiler.

Turns an adjusted trial balance into the face of the financial statements
required by the Fifth Schedule to the Companies Act 2017, with every line that
needs one carrying a cross-reference to its numbered note.

Two things here are easy to get wrong and are handled explicitly:

* The profit for the year has to be closed to unappropriated profit before the
  balance sheet can balance. An unadjusted trial balance balances because the
  profit and loss accounts are still open; a *balance sheet* only balances once
  they are not. This is the step that makes the accounting equation a real
  check rather than a restatement of debit/credit parity.

* Contra lines are presented inside their parent's total, not as separate
  captions. Accumulated depreciation appears in the fixed asset note and the
  balance sheet shows the written down value.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from ..coa.taxonomy import Taxonomy
from ..ledger import Element, TrialBalance
from ..money import PARITY_TOLERANCE, ZERO, quantise, total
from ..verify.invariants import Cell, Invariant, InvariantSet, Severity
from .model import Section, Statement, StatementLine, StatementPack

RETAINED_EARNINGS = "BS.EQ.RETAINED"

# The order the Fifth Schedule presents the balance sheet in: capital and
# liabilities first, then the assets they fund.
BALANCE_SHEET_ORDER = (
    "Share capital and reserves",
    "Non-current liabilities",
    "Current liabilities",
    "Non-current assets",
    "Current assets",
)

# Where the subtotals fall in the profit and loss. Each break names the last
# statutory line it comes after; the position is resolved through the
# taxonomy's presentation order rather than by matching the line itself, so a
# company with no finance cost still gets its profit before taxation line in
# the right place instead of at the foot.
PROFIT_AND_LOSS_BREAKS = (
    ("Gross profit", "PL.COST_OF_SALES", "subtotal"),
    ("Profit before taxation", "PL.FINANCE_COST", "subtotal"),
    ("Profit for the year", "PL.TAXATION", "total"),
)

# Statements that show figures for their own sake rather than as a breakdown of
# a balance sheet caption, and so must not inherit note references.
NO_CROSS_REFERENCE = ("changes_in_equity",)


def _period_heading(period_end: str | None) -> str:
    """"30 June 2025" from "2025-06-30".

    A statutory statement is headed "As at <date>" or "For the year ended
    <date>"; without the date the heading is not merely terse, it is wrong --
    the reader cannot tell which year they are holding. Returns an empty string
    for anything unparseable rather than guessing, because a wrong date on the
    face of a statement is worse than a missing one.
    """
    if not period_end:
        return ""
    try:
        parsed = date.fromisoformat(str(period_end)[:10])
    except ValueError:
        return ""
    return f"{parsed.day} {parsed.strftime('%B')} {parsed.year}"


def compile_pack(
    adjusted: TrialBalance,
    taxonomy: Taxonomy,
    *,
    entity_name: str,
    prior: TrialBalance | None = None,
    period_end: str | None = None,
) -> StatementPack:
    """Build the primary statements. Notes are attached separately by ``notes``."""
    pack = StatementPack(
        entity_name=entity_name,
        period_label=adjusted.period_label,
        standard=taxonomy.standard,
        currency=adjusted.currency,
    )

    unclassified = adjusted.unclassified()
    if unclassified:
        names = ", ".join(f"{ln.account.code} {ln.account.name}" for ln in unclassified[:5])
        pack.exceptions.append(
            f"{len(unclassified)} account(s) are not mapped to a reporting line: {names}"
        )

    current = _totals_by_line(adjusted, taxonomy)
    previous = _totals_by_line(prior, taxonomy) if prior is not None else None

    profit = _profit_for_the_year(current)
    prior_profit = _profit_for_the_year(previous) if previous is not None else None

    # Balance sheet first, which is also the order note numbers run in.
    pack.statements.append(_balance_sheet(taxonomy, current, previous, profit, prior_profit))
    pack.statements.append(_profit_and_loss(taxonomy, current, previous))
    pack.statements.append(_changes_in_equity(taxonomy, current, profit))

    # The three builders author the wording; the date is appended here so the
    # period is stated once rather than threaded through each of them.
    heading = _period_heading(period_end)
    if heading:
        for statement in pack.statements:
            statement.subtitle = f"{statement.subtitle} {heading}".strip()

    delta = _equation_delta(pack.statement("balance_sheet"))
    if abs(delta) > PARITY_TOLERANCE:
        pack.exceptions.append(
            f"Balance sheet does not balance: assets less equity and liabilities = {delta}"
        )

    return pack


def _totals_by_line(
    trial_balance: TrialBalance | None, taxonomy: Taxonomy
) -> dict[str, Decimal] | None:
    """Aggregate account balances up to statutory lines, folding contras in."""
    if trial_balance is None:
        return None

    totals: dict[str, Decimal] = {}
    for line in trial_balance.postable:
        code = line.account.line_code
        if not code:
            continue
        totals[code] = quantise(totals.get(code, ZERO) + line.balance)

    # A contra line is not presented in its own right; roll it into its parent.
    for reporting_line in taxonomy:
        if reporting_line.contra and reporting_line.code in totals:
            parent = reporting_line.rolls_into
            totals[parent] = quantise(totals.get(parent, ZERO) + totals[reporting_line.code])
    return totals


def _profit_for_the_year(totals: dict[str, Decimal] | None) -> Decimal:
    if totals is None:
        return ZERO
    # Income is carried as a credit (negative), expenses as debits (positive),
    # so profit is the negative of the profit and loss total.
    return quantise(-total(v for k, v in totals.items() if k.startswith("PL.")))


def _profit_and_loss(
    taxonomy: Taxonomy,
    current: dict[str, Decimal],
    previous: dict[str, Decimal] | None,
) -> Statement:
    """Lines in presentation order, with subtotals struck where they belong.

    Subtotals are interleaved rather than collected at the foot: a reader
    expects gross profit immediately under cost of sales, not below the tax
    charge.
    """
    statement = Statement(
        key="profit_and_loss",
        title="Statement of Profit or Loss",
        subtitle="For the year ended",
    )

    presented = [
        line
        for line in taxonomy.for_statement("profit_and_loss")
        if not line.contra and line.code in current
    ]
    breaks = [
        (caption, taxonomy[anchor].order, emphasis)
        for caption, anchor, emphasis in PROFIT_AND_LOSS_BREAKS
    ]

    section = Section(title="")
    accumulated: list[str] = []
    pending = list(breaks)

    def strike_up_to(order: int) -> None:
        while pending and pending[0][1] < order:
            caption, _, emphasis = pending.pop(0)
            section.lines.append(
                _subtotal(caption, tuple(accumulated), current, previous, emphasis)
            )

    for line in presented:
        strike_up_to(line.order)
        sign = -1 if line.element is Element.INCOME else 1
        section.lines.append(
            StatementLine(
                line_code=line.code,
                caption=line.name,
                current=quantise(sign * current[line.code]),
                prior=(
                    quantise(sign * previous.get(line.code, ZERO)) if previous is not None else None
                ),
            )
        )
        accumulated.append(line.code)

    strike_up_to(10**9)
    statement.sections.append(section)
    return statement


def _subtotal(
    caption: str,
    codes: tuple[str, ...],
    current: dict[str, Decimal],
    previous: dict[str, Decimal] | None,
    emphasis: str,
) -> StatementLine:
    return StatementLine(
        line_code=f"COMPUTED.{caption.replace(' ', '_').upper()}",
        caption=caption,
        current=_profit_contribution(current, codes),
        prior=_profit_contribution(previous, codes) if previous is not None else None,
        computed_from=codes,
        emphasis=emphasis,
    )


def _profit_contribution(
    totals: dict[str, Decimal] | None, codes: tuple[str, ...]
) -> Decimal | None:
    """Profit contributed by a set of lines, in the sign the reader expects."""
    if totals is None:
        return None
    return quantise(-total(totals.get(code, ZERO) for code in codes))


def _balance_sheet(
    taxonomy: Taxonomy,
    current: dict[str, Decimal],
    previous: dict[str, Decimal] | None,
    profit: Decimal,
    prior_profit: Decimal | None,
) -> Statement:
    statement = Statement(
        key="balance_sheet", title="Statement of Financial Position", subtitle="As at"
    )

    closed = _close_to_equity(current, profit)
    closed_prior = _close_to_equity(previous, prior_profit or ZERO) if previous else None

    for section_title in BALANCE_SHEET_ORDER:
        lines = [
            line
            for line in taxonomy.for_statement("balance_sheet")
            if line.section == section_title and not line.contra and line.code in closed
        ]
        if not lines:
            continue

        section = Section(title=section_title, total_caption=f"Total {section_title.lower()}")
        for line in lines:
            # Liabilities and equity read as positive figures on the face.
            sign = -1 if line.element in (Element.LIABILITY, Element.EQUITY) else 1
            section.lines.append(
                StatementLine(
                    line_code=line.code,
                    caption=line.name,
                    current=quantise(sign * closed[line.code]),
                    prior=(
                        quantise(sign * closed_prior.get(line.code, ZERO))
                        if closed_prior is not None
                        else None
                    ),
                )
            )
        statement.sections.append(section)

    asset_sections = ("Non-current assets", "Current assets")
    funding_sections = (
        "Share capital and reserves",
        "Non-current liabilities",
        "Current liabilities",
    )
    statement.footer.extend(
        [
            StatementLine(
                line_code="COMPUTED.TOTAL_EQUITY_AND_LIABILITIES",
                caption="Total equity and liabilities",
                current=_section_total(statement, funding_sections),
                computed_from=funding_sections,
                emphasis="total",
            ),
            StatementLine(
                line_code="COMPUTED.TOTAL_ASSETS",
                caption="Total assets",
                current=_section_total(statement, asset_sections),
                computed_from=asset_sections,
                emphasis="total",
            ),
        ]
    )
    return statement


def _close_to_equity(
    totals: dict[str, Decimal] | None, profit: Decimal
) -> dict[str, Decimal] | None:
    if totals is None:
        return None
    closed = dict(totals)
    closed[RETAINED_EARNINGS] = quantise(closed.get(RETAINED_EARNINGS, ZERO) - profit)
    return closed


def _changes_in_equity(
    taxonomy: Taxonomy, current: dict[str, Decimal], profit: Decimal
) -> Statement:
    statement = Statement(
        key="changes_in_equity",
        title="Statement of Changes in Equity",
        subtitle="For the year ended",
    )

    section = Section(title="")
    for line in taxonomy.for_statement("balance_sheet"):
        if line.element is not Element.EQUITY or line.code not in current:
            continue
        section.lines.append(
            StatementLine(
                line_code=line.code,
                caption=f"Balance at 1 July - {line.name.lower()}",
                current=quantise(-current[line.code]),
            )
        )

    # Not a computed subtotal: this is a movement in its own right and has to
    # count towards the closing balance.
    section.lines.append(
        StatementLine(
            line_code="EQUITY.PROFIT_FOR_THE_YEAR",
            caption="Profit for the year",
            current=profit,
            indent=1,
        )
    )
    statement.sections.append(section)

    statement.footer.append(
        StatementLine(
            line_code="COMPUTED.CLOSING_EQUITY",
            caption="Balance at 30 June",
            current=section.total,
            computed_from=tuple(line.line_code for line in section.lines),
            emphasis="total",
        )
    )
    return statement


def _section_total(statement: Statement, titles: tuple[str, ...]) -> Decimal:
    return total(section.total for section in statement.sections if section.title in titles)


def _equation_delta(balance_sheet: Statement) -> Decimal:
    assets = balance_sheet.line("COMPUTED.TOTAL_ASSETS")
    funding = balance_sheet.line("COMPUTED.TOTAL_EQUITY_AND_LIABILITIES")
    return quantise(assets.current - funding.current)


def invariants_for(pack: StatementPack) -> InvariantSet:
    """The accounting equation, expressed for the symbolic checker.

    This is where it belongs: on a trial balance the equation is algebraically
    identical to debit/credit parity and only becomes an independent statement
    once the profit and loss has been closed to equity.
    """
    model = InvariantSet()
    balance_sheet = pack.statement("balance_sheet")
    if balance_sheet is None:
        return model

    terms: dict[str, Decimal] = {}
    for section in balance_sheet.sections:
        sign = Decimal(1) if section.title.endswith("assets") else Decimal(-1)
        for line in section.lines:
            key = f"bs:{line.line_code}"
            model.add_cell(Cell(key=key, value=line.current, label=line.caption))
            terms[key] = sign

    model.add(
        Invariant(
            name="accounting_equation",
            terms=terms,
            severity=Severity.BLOCKING,
            explain="Total assets must equal total equity and liabilities.",
        )
    )
    return model
