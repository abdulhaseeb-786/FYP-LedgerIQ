"""Wire shapes.

Money crosses the wire as a string. JSON numbers are IEEE doubles, and a
balance sheet that survives Decimal arithmetic all the way through the engine
only to be rounded by ``JSON.parse`` would be a poor way to lose the guarantee
the whole system is built on. The client formats the strings; it never does
arithmetic on them.
"""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_serializer


class Model(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def _money(value: Decimal | None) -> str | None:
    return None if value is None else f"{value:.2f}"


class EngagementIn(Model):
    client_name: str = Field(min_length=1, max_length=200)
    period_label: str = Field(min_length=1, max_length=60)
    period_start: str
    period_end: str
    standard: str = ""


class EngagementOut(Model):
    id: str
    client_name: str
    period_label: str
    period_start: str
    period_end: str
    standard: str
    stage: str
    is_finalised: bool = False
    finalised_at: str | None = None
    your_role: str | None = None
    accounts: int = 0
    documents: int = 0
    entries: int = 0


class SourceOut(Model):
    document_id: str | None = None
    page: int | None = None
    bbox: list[float] | None = None


class AccountOut(Model):
    code: str
    name: str
    balance: Decimal
    unadjusted_balance: Decimal
    is_subtotal: bool
    element: str | None
    line_code: str | None
    confidence: float
    classified_by: str
    polarity_note: str
    source: SourceOut | None = None

    @field_serializer("balance", "unadjusted_balance")
    def _amounts(self, value: Decimal) -> str:
        return _money(value)


class TrialBalanceOut(Model):
    period_label: str
    currency: str
    accounts: list[AccountOut]
    total_debits: Decimal
    total_credits: Decimal
    parity_delta: Decimal
    unclassified: int

    @field_serializer("total_debits", "total_credits", "parity_delta")
    def _amounts(self, value: Decimal) -> str:
        return _money(value)


class DiagnosisOut(Model):
    cell_key: str
    label: str
    old_value: Decimal
    new_value: Decimal
    rationale: str
    plausibility: float
    source: SourceOut | None = None

    @field_serializer("old_value", "new_value")
    def _amounts(self, value: Decimal) -> str:
        return _money(value)


class SheetOut(Model):
    """One other trial balance found in the same workbook."""

    sheet: str
    describes: str
    rows: int
    debits: Decimal
    credits: Decimal
    balanced: bool

    @field_serializer("debits", "credits")
    def _amounts(self, value: Decimal) -> str:
        return _money(value)


class IngestOut(Model):
    document_id: str
    filename: str
    backend: str
    pages: int
    rows: int
    columns: str
    parity_delta: Decimal
    violations: list[str]
    escalations: list[str]
    skipped_rows: list[str]
    notes: list[str] = []
    candidates: list[SheetOut] = []
    ambiguous: bool
    suspects: list[DiagnosisOut]

    @field_serializer("parity_delta")
    def _amount(self, value: Decimal) -> str:
        return _money(value)


class DecisionOut(Model):
    account_code: str
    account_name: str
    line_code: str | None
    confidence: float
    method: str
    polarity_note: str
    needs_review: bool
    alternatives: list[str]


class ClassifyOut(Model):
    coverage: float
    decisions: list[DecisionOut]
    unresolved: int
    reclassified: int


class JournalLineOut(Model):
    account: str
    name: str
    side: str
    amount: str


class JournalEntryOut(Model):
    ref: str
    date: str
    narration: str
    workings: str
    lines: list[JournalLineOut]


class StatementLineOut(Model):
    line_code: str
    caption: str
    current: Decimal
    prior: Decimal | None
    note_number: int | None
    indent: int
    emphasis: str
    is_computed: bool

    @field_serializer("current", "prior")
    def _amounts(self, value: Decimal | None) -> str | None:
        return _money(value)


class SectionOut(Model):
    title: str
    total_caption: str
    total: Decimal
    lines: list[StatementLineOut]

    @field_serializer("total")
    def _amount(self, value: Decimal) -> str:
        return _money(value)


class StatementOut(Model):
    key: str
    title: str
    subtitle: str
    sections: list[SectionOut]
    footer: list[StatementLineOut]


class NoteRowOut(Model):
    caption: str
    current: Decimal | None
    prior: Decimal | None
    indent: int
    emphasis: str

    @field_serializer("current", "prior")
    def _amounts(self, value: Decimal | None) -> str | None:
        return _money(value)


class NoteOut(Model):
    number: int
    title: str
    narrative: str
    line_codes: list[str]
    rows: list[NoteRowOut]
    matrix_headings: list[str]
    matrix: list[list[str]]


class PackOut(Model):
    entity_name: str
    period_label: str
    standard: str
    currency: str
    statements: list[StatementOut]
    notes: list[NoteOut]
    exceptions: list[str]
    is_issuable: bool
    entries: list[JournalEntryOut]


class CorrectionIn(Model):
    code: str = Field(max_length=40)
    # Accepted as a string so the client cannot round it through a double on
    # the way here. Parsed to Decimal by the service.
    value: str = Field(max_length=32)
    reason: str = Field(min_length=1, max_length=300)


class ScheduleIn(Model):
    kind: str = Field(max_length=40)
    rows: list[dict] = Field(max_length=10_000)


class RatioOut(Model):
    name: str
    current: Decimal | None
    prior: Decimal | None
    unit: str
    basis: str
    direction: str
    is_flagged: bool

    @field_serializer("current", "prior")
    def _amounts(self, value: Decimal | None) -> str | None:
        return None if value is None else f"{value}"


class AuditEventOut(Model):
    at: str
    action: str
    detail: str
    actor_name: str = ""
    correlation_id: str = ""


class HealthOut(Model):
    status: str
    version: str = ""
    taxonomy: str
    taxonomy_version: str
    rate_version: str
    semantic_matching: bool
    vision_enabled: bool
    vision_model: str
    gpu: str | None
    vram_total_mb: int | None
    vram_free_mb: int | None
    licensed: bool = False
    licensed_to: str = ""
    licence_warning: str = ""
    development_build: bool = False
