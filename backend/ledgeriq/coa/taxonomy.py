"""Module 1 -- the statutory target taxonomy.

Loads the reporting lines a client's chart of accounts has to be mapped onto.
The taxonomy is data, not code: adding a Fourth Schedule variant, or reacting to
an amendment, is a new YAML file rather than a release.
"""

from __future__ import annotations

import functools
from dataclasses import dataclass, field

import yaml

from ..ledger import Element, Side
from ..paths import bundled_data

TAXONOMY_DIR = bundled_data() / "taxonomy"
DEFAULT_STANDARD = "fifth_schedule"


@dataclass(frozen=True, slots=True)
class ReportingLine:
    code: str
    name: str
    element: Element
    statement: str
    section: str
    order: int
    keywords: tuple[str, ...] = ()
    note_required: bool = False
    note_kind: str = "breakup"
    # A contra line sits inside another line's total with the opposite sign --
    # accumulated depreciation against cost, provisions against trade debts.
    contra: bool = False
    rolls_into: str | None = None
    # Where an account goes when its balance is on the unexpected side.
    flip_to: str | None = None

    @property
    def expected_side(self) -> Side:
        natural = self.element.natural_side
        return natural.opposite if self.contra else natural

    @property
    def match_text(self) -> str:
        """What the matcher actually compares against.

        Keywords are folded into the line name because client accounts are
        abbreviated ("Cash - HQ") and a bare statutory caption embeds poorly
        against them.
        """
        return ", ".join((self.name, *self.keywords))


@dataclass(slots=True)
class Taxonomy:
    standard: str
    version: str
    applies_to: str
    lines: list[ReportingLine] = field(default_factory=list)
    _index: dict[str, ReportingLine] = field(init=False, repr=False, default_factory=dict)

    def __post_init__(self) -> None:
        self._index = {line.code: line for line in self.lines}

    def __iter__(self):
        return iter(self.lines)

    def __len__(self) -> int:
        return len(self.lines)

    def __getitem__(self, code: str) -> ReportingLine:
        return self._index[code]

    def get(self, code: str) -> ReportingLine | None:
        return self._index.get(code)

    def in_presentation_order(self) -> list[ReportingLine]:
        return sorted(self.lines, key=lambda line: line.order)

    def for_statement(self, statement: str) -> list[ReportingLine]:
        return [line for line in self.in_presentation_order() if line.statement == statement]

    def sections(self, statement: str) -> list[str]:
        seen: list[str] = []
        for line in self.for_statement(statement):
            if line.section not in seen:
                seen.append(line.section)
        return seen

    def children_of(self, code: str) -> list[ReportingLine]:
        return [line for line in self.lines if line.rolls_into == code]


@functools.lru_cache(maxsize=4)
def load(standard: str = DEFAULT_STANDARD) -> Taxonomy:
    path = TAXONOMY_DIR / f"{standard}.yaml"
    if not path.exists():
        available = ", ".join(sorted(p.stem for p in TAXONOMY_DIR.glob("*.yaml")))
        raise FileNotFoundError(f"no taxonomy {standard!r}; available: {available}")

    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    lines = [_line(entry) for entry in raw["lines"]]
    _validate(lines)
    return Taxonomy(
        standard=raw["standard"],
        version=str(raw.get("version", "")),
        applies_to=raw.get("applies_to", ""),
        lines=lines,
    )


def _line(entry: dict) -> ReportingLine:
    return ReportingLine(
        code=entry["code"],
        name=entry["name"],
        element=Element(entry["element"]),
        statement=entry["statement"],
        section=entry["section"],
        order=int(entry["order"]),
        keywords=tuple(entry.get("keywords", ())),
        note_required=entry.get("note") == "required",
        note_kind=entry.get("note_kind", "breakup"),
        contra=bool(entry.get("contra", False)),
        rolls_into=entry.get("rolls_into"),
        flip_to=entry.get("flip_to"),
    )


def _validate(lines: list[ReportingLine]) -> None:
    codes = {line.code for line in lines}
    if len(codes) != len(lines):
        raise ValueError("duplicate line codes in taxonomy")
    for line in lines:
        for label, target in (("rolls_into", line.rolls_into), ("flip_to", line.flip_to)):
            if target and target not in codes:
                raise ValueError(f"{line.code}.{label} points at unknown line {target!r}")
        if line.contra and not line.rolls_into:
            raise ValueError(f"{line.code} is a contra line but does not name a parent")
