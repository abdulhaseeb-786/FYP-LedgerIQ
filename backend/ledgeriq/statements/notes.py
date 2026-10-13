"""Numbered explanatory notes.

Under the Fifth Schedule the face of the statements is only the cover: every
material line has to carry a note reference, and the notes have to appear in
the same order the lines do. Numbering is therefore derived from the taxonomy's
presentation order rather than stored anywhere -- insert a line into the
taxonomy and every downstream note renumbers itself, including the references
printed on the face.

The first three notes are the standard preamble every set of accounts opens
with. Line notes start after them.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..adjustments.schedules import DepreciationSchedule
from ..coa.taxonomy import Taxonomy
from ..ledger import Element, TrialBalance
from ..money import PARITY_TOLERANCE, ZERO, quantise, total
from .compiler import NO_CROSS_REFERENCE
from .model import Note, NoteRow, StatementPack

PREAMBLE_NOTES = 3


@dataclass(slots=True)
class EntityProfile:
    """The handful of facts the preamble notes need. Supplied per client."""

    name: str
    incorporation: str = ""
    registered_office: str = ""
    principal_activity: str = ""
    framework: str = (
        "the accounting and reporting standards applicable in Pakistan for Small-Sized "
        "Entities, comprising the Accounting Standard for Small-Sized Entities issued by "
        "the Institute of Chartered Accountants of Pakistan and the provisions of and "
        "directives issued under the Companies Act, 2017"
    )
    policies: tuple[str, ...] = ()


DEFAULT_POLICIES = (
    "Property, plant and equipment are stated at cost less accumulated depreciation and "
    "impairment. Depreciation is charged to the profit or loss applying the rates disclosed "
    "in note 4, on a pro rata basis from the date an asset is available for use.",
    "Stock in trade is valued at the lower of cost and net realisable value.",
    "Trade debts are carried at invoice value less an allowance for expected credit losses "
    "determined by reference to the ageing of balances outstanding at the reporting date.",
    "Revenue is recognised when control of the goods or services passes to the customer.",
    "Provision for current taxation is based on taxable income at the applicable rate, after "
    "taking account of the minimum tax charge on turnover where that is higher.",
)


def attach_notes(
    pack: StatementPack,
    adjusted: TrialBalance,
    taxonomy: Taxonomy,
    *,
    entity: EntityProfile,
    depreciation: DepreciationSchedule | None = None,
    prior: TrialBalance | None = None,
) -> StatementPack:
    """Build the note tree and write the cross-references onto the face."""
    pack.notes = list(_preamble(entity))

    number = PREAMBLE_NOTES + 1
    for line in taxonomy.in_presentation_order():
        if not line.note_required or not _appears_on_the_face(pack, line.code):
            continue

        if line.note_kind == "fixed_asset_schedule" and depreciation is not None:
            note = _fixed_asset_note(number, line.name, depreciation)
        else:
            note = _breakup_note(number, line.code, line.name, adjusted, taxonomy, prior)

        # A note with a single row that just repeats the face is noise.
        if not note.is_matrix and len(note.rows) < 2:
            continue

        pack.notes.append(note)
        _cross_reference(pack, line.code, number)
        number += 1

    pack.exceptions.extend(_reconcile_to_the_face(pack))
    return pack


def _reconcile_to_the_face(pack: StatementPack) -> list[str]:
    """A note that disagrees with the line it explains is a reportable exception.

    The usual cause is a schedule maintained outside the ledger: an asset sits
    in the fixed asset register but was never capitalised, so the note shows a
    written down value the balance sheet has never heard of. Silently trusting
    either source would produce a statement pack that looks clean and is wrong.
    """
    problems = []
    for note in pack.notes:
        for line_code in note.line_codes:
            for statement in pack.statements:
                if statement.key in NO_CROSS_REFERENCE:
                    continue
                face = statement.line(line_code)
                if face is None:
                    continue
                if abs(note.total - face.current) > PARITY_TOLERANCE:
                    problems.append(
                        f"Note {note.number} ({note.title}) totals {note.total} but "
                        f"{statement.title} shows {face.current}; "
                        f"difference {quantise(note.total - face.current)}"
                    )
    return problems


def _appears_on_the_face(pack: StatementPack, line_code: str) -> bool:
    return any(statement.line(line_code) is not None for statement in pack.statements)


def _cross_reference(pack: StatementPack, line_code: str, number: int) -> None:
    for statement in pack.statements:
        if statement.key in NO_CROSS_REFERENCE:
            continue
        line = statement.line(line_code)
        if line is not None:
            line.note_number = number


def _preamble(entity: EntityProfile) -> list[Note]:
    activity = entity.principal_activity or "trading and general business"
    incorporation = entity.incorporation or "Pakistan"
    office = (
        f" Its registered office is situated at {entity.registered_office}."
        if entity.registered_office
        else ""
    )

    policies = entity.policies or DEFAULT_POLICIES
    return [
        Note(
            number=1,
            title="Status and nature of business",
            narrative=(
                f"{entity.name} was incorporated in {incorporation} under the Companies Act, 2017. "
                f"The principal activity of the company is {activity}.{office}"
            ),
        ),
        Note(
            number=2,
            title="Basis of preparation",
            narrative=(
                "These financial statements have been prepared in accordance with "
                f"{entity.framework}. "
                "They have been prepared under the historical cost convention and are presented in "
                "Pakistan Rupees, which is the company's functional currency."
            ),
        ),
        Note(
            number=3,
            title="Significant accounting policies",
            narrative="The significant accounting policies applied are set out below.",
            rows=[NoteRow(caption=policy) for policy in policies],
        ),
    ]


def _breakup_note(
    number: int,
    line_code: str,
    caption: str,
    adjusted: TrialBalance,
    taxonomy: Taxonomy,
    prior: TrialBalance | None,
) -> Note:
    """List the underlying accounts that make up a statutory line."""
    reporting_line = taxonomy[line_code]
    credit_side = reporting_line.element in (Element.LIABILITY, Element.EQUITY, Element.INCOME)
    sign = -1 if credit_side else 1

    prior_by_account = (
        {ln.account.code: ln.balance for ln in prior.postable} if prior is not None else {}
    )

    rows: list[NoteRow] = []
    for account in _accounts_for(adjusted, line_code):
        rows.append(
            NoteRow(
                caption=account.account.name,
                current=quantise(sign * account.balance),
                prior=(
                    quantise(sign * prior_by_account[account.account.code])
                    if account.account.code in prior_by_account
                    else None
                ),
            )
        )

    # Contra lines are disclosed inside the note they roll into, shown as a
    # deduction, which is how a reader expects to see a provision presented.
    for contra in taxonomy.children_of(line_code):
        contra_total = total(
            ln.balance for ln in adjusted.postable if ln.account.line_code == contra.code
        )
        if contra_total:
            rows.append(
                NoteRow(
                    caption=contra.name, current=quantise(sign * contra_total), indent=1
                )
            )

    rows.append(
        NoteRow(
            caption=caption,
            current=total(row.current for row in rows if row.current is not None),
            emphasis="total",
        )
    )
    return Note(number=number, title=caption, line_codes=(line_code,), rows=rows)


def _accounts_for(adjusted: TrialBalance, line_code: str):
    return sorted(
        (ln for ln in adjusted.postable if ln.account.line_code == line_code and ln.balance),
        key=lambda ln: ln.account.code,
    )


FIXED_ASSET_COLUMNS = (
    "",
    "Cost at 1 July",
    "Additions",
    "Disposals",
    "Cost at 30 June",
    "Depreciation at 1 July",
    "Charge for the year",
    "On disposals",
    "Depreciation at 30 June",
    "Written down value",
    "Rate %",
)


def _fixed_asset_note(number: int, caption: str, schedule: DepreciationSchedule) -> Note:
    """The multi-column disclosure the Fifth Schedule prescribes for fixed assets."""
    matrix: list[tuple] = []
    running = [ZERO] * 8

    for category, rows in schedule.by_category().items():
        figures = [
            total(r.opening_cost for r in rows),
            total(r.additions for r in rows),
            total(r.disposals_cost for r in rows),
            total(r.closing_cost for r in rows),
            total(r.opening_depreciation for r in rows),
            total(r.charge for r in rows),
            total(r.disposals_depreciation for r in rows),
            total(r.closing_depreciation for r in rows),
        ]
        running = [quantise(a + b) for a, b in zip(running, figures)]
        written_down = quantise(figures[3] - figures[7])
        rates = sorted({str(r.asset.rate) for r in rows})
        matrix.append((category, *figures, written_down, " / ".join(rates)))

    matrix.append(("", *running, quantise(running[3] - running[7]), ""))
    return Note(
        number=number,
        title=caption,
        line_codes=("BS.NCA.PPE",),
        matrix_headings=FIXED_ASSET_COLUMNS,
        matrix=matrix,
        disclosed_total=quantise(running[3] - running[7]),
    )
