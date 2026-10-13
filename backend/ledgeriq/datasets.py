"""Reading the working files the later modules need.

A trial balance is one kind of document. Bank reconciliation needs a statement
and a cash book; three-way matching needs three documents; the tax modules need
a payment register; journal testing needs a general ledger extract. All of them
arrive as spreadsheets or CSVs with headers nobody agreed on.

Rather than a bespoke parser each, a dataset is declared as a list of fields
with the header words each one answers to. Column matching is done on the
header text because -- unlike a trial balance, which is often a bare grid --
these exports always carry one. Where a header is missing or unrecognised, the
field is reported as unmapped rather than guessed at, and the user maps it by
hand once.

Every value is validated on the way in. A date that will not parse or an amount
that is not a number becomes a row-level problem the user can see and fix, not
an exception three screens later when a solver runs.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from .errors import ColumnsNotIdentified, ValidationError
from .ingest.document import Table
from .money import try_parse_amount


class Kind(enum.StrEnum):
    BANK_STATEMENT = "bank_statement"
    CASH_BOOK = "cash_book"
    PAYMENT_REGISTER = "payment_register"
    PURCHASE_REGISTER = "purchase_register"
    PURCHASE_ORDERS = "purchase_orders"
    GOODS_RECEIVED = "goods_received"
    SUPPLIER_INVOICES = "supplier_invoices"
    GENERAL_LEDGER = "general_ledger"


class FieldType(enum.StrEnum):
    TEXT = "text"
    AMOUNT = "amount"
    QUANTITY = "quantity"
    DATE = "date"
    TIMESTAMP = "timestamp"
    FLAG = "flag"


@dataclass(frozen=True, slots=True)
class Field_:
    name: str
    type: FieldType
    headers: tuple[str, ...]
    required: bool = True
    default: str = ""
    # A debit/credit pair collapses into one signed amount. The partner field
    # is subtracted from this one.
    negative_of: str = ""


@dataclass(frozen=True, slots=True)
class Spec:
    kind: Kind
    title: str
    fields: tuple[Field_, ...]
    # What the file is for, shown on the upload screen so the user knows which
    # of three similar exports to pick.
    describes: str = ""

    def field(self, name: str) -> Field_ | None:
        return next((f for f in self.fields if f.name == name), None)

    @property
    def required_names(self) -> tuple[str, ...]:
        return tuple(f.name for f in self.fields if f.required)


def _f(name, type_, *headers, required=True, default="", negative_of="") -> Field_:
    return Field_(name, type_, tuple(headers), required, default, negative_of)


T, A, Q, D, TS, F = (
    FieldType.TEXT,
    FieldType.AMOUNT,
    FieldType.QUANTITY,
    FieldType.DATE,
    FieldType.TIMESTAMP,
    FieldType.FLAG,
)

# Header synonyms are lowercase and matched on whole words after punctuation is
# stripped, so "Txn Date", "TRANSACTION DATE" and "date_posted" all land.
SPECS: dict[Kind, Spec] = {
    Kind.BANK_STATEMENT: Spec(
        Kind.BANK_STATEMENT,
        "Bank statement",
        describes="the statement as issued by the bank",
        fields=(
            _f("ref", T, "ref", "reference", "id", "serial", "sr", required=False),
            _f("when", D, "date", "txn date", "transaction date", "value date", "posting date"),
            _f("description", T, "description", "narration", "particulars", "details", "remarks"),
            _f("amount", A, "amount", "credit", "deposit", "receipt"),
            _f(
                "withdrawal",
                A,
                "debit",
                "withdrawal",
                "payment",
                required=False,
                negative_of="amount",
            ),
            _f("balance", A, "balance", "running balance", required=False),
        ),
    ),
    Kind.CASH_BOOK: Spec(
        Kind.CASH_BOOK,
        "Cash book",
        describes="the bank account as recorded in the client's own ledger",
        fields=(
            _f("ref", T, "ref", "reference", "voucher", "voucher no", "cheque", required=False),
            _f("when", D, "date", "txn date", "transaction date", "posting date"),
            _f("description", T, "description", "narration", "particulars", "details"),
            _f("amount", A, "amount", "receipt", "debit", "in"),
            _f("payment", A, "payment", "credit", "out", required=False, negative_of="amount"),
        ),
    ),
    Kind.PAYMENT_REGISTER: Spec(
        Kind.PAYMENT_REGISTER,
        "Vendor payment register",
        describes="payments to suppliers, for withholding tax review",
        fields=(
            _f("ref", T, "ref", "voucher", "voucher no", "payment ref"),
            _f("when", D, "date", "payment date", "voucher date"),
            _f("payee", T, "payee", "vendor", "supplier", "party", "name"),
            _f("payee_ntn", T, "ntn", "tax number", "national tax number", required=False),
            _f("gross_amount", A, "amount", "gross", "gross amount", "payment"),
            _f("category", T, "category", "type", "nature", "section", default="goods"),
            _f("tax_deducted", A, "tax", "wht", "withheld", "tax deducted", required=False),
            _f(
                "payee_is_company", F, "company", "is company", "corporate", required=False
            ),
            _f(
                "payee_on_active_list",
                F,
                "filer",
                "active",
                "atl",
                "active taxpayer",
                required=False,
                default="yes",
            ),
        ),
    ),
    Kind.PURCHASE_REGISTER: Spec(
        Kind.PURCHASE_REGISTER,
        "Purchase register",
        describes="purchase invoices, for sales tax input validation",
        fields=(
            _f("ref", T, "ref", "invoice", "invoice no", "bill no"),
            _f("when", D, "date", "invoice date"),
            _f("supplier", T, "supplier", "vendor", "party", "name"),
            _f("supplier_strn", T, "strn", "sales tax number", "registration", required=False),
            _f("taxable_value", A, "value", "taxable value", "amount", "net"),
            _f("input_tax_claimed", A, "input tax", "sales tax", "tax", "gst"),
            _f("rate_code", T, "rate", "rate code", "category", required=False, default="standard"),
            _f("has_tax_invoice", F, "invoice held", "tax invoice", required=False, default="yes"),
        ),
    ),
    Kind.GENERAL_LEDGER: Spec(
        Kind.GENERAL_LEDGER,
        "General ledger",
        describes="every journal line for the period, for ISA 240 testing",
        fields=(
            _f("ref", T, "ref", "voucher", "journal", "entry", "id"),
            _f("posted_at", TS, "posted", "posted at", "created", "entered", "timestamp"),
            _f("effective_date", D, "date", "effective date", "transaction date", "value date"),
            _f("account_code", T, "account", "code", "account code", "gl code"),
            _f("amount", A, "amount", "debit", "value"),
            _f("credit", A, "credit", required=False, negative_of="amount"),
            _f("user", T, "user", "posted by", "created by", "operator", required=False),
            _f("narration", T, "narration", "description", "particulars", required=False),
        ),
    ),
}

# The three procurement documents share a shape.
for kind, title, describes in (
    (Kind.PURCHASE_ORDERS, "Purchase orders", "what was ordered"),
    (Kind.GOODS_RECEIVED, "Goods received notes", "what actually arrived"),
    (Kind.SUPPLIER_INVOICES, "Supplier invoices", "what the supplier billed"),
):
    SPECS[kind] = Spec(
        kind,
        title,
        describes=describes,
        fields=(
            _f("ref", T, "ref", "line", "line no", "id", "item no"),
            _f("description", T, "description", "item", "particulars", "product"),
            _f("quantity", Q, "quantity", "qty", "units"),
            _f("unit", T, "unit", "uom", "measure", required=False, default="each"),
            _f(
                "unit_price",
                A,
                "price",
                "rate",
                "unit price",
                required=(kind is not Kind.GOODS_RECEIVED),
                default="0",
            ),
        ),
    )


@dataclass(slots=True)
class Problem:
    row: int
    field: str
    message: str

    def __str__(self) -> str:
        return f"row {self.row}: {self.field} {self.message}"


@dataclass(slots=True)
class Parsed:
    kind: Kind
    rows: list[dict] = field(default_factory=list)
    mapping: dict[str, int] = field(default_factory=dict)
    unmapped: list[str] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)
    skipped: int = 0

    @property
    def is_usable(self) -> bool:
        return bool(self.rows) and not self.unmapped

    def describe_mapping(self) -> str:
        return ", ".join(f"{name}=col{index}" for name, index in sorted(self.mapping.items()))


def read(table: Table, kind: Kind, *, mapping: dict[str, int] | None = None) -> Parsed:
    """Turn a reconstructed table into validated rows for one dataset kind."""
    spec = SPECS.get(kind)
    if spec is None:
        raise ValidationError(f"unknown dataset {kind!r}")

    resolved = dict(mapping or {}) or infer_mapping(table, spec)
    result = Parsed(kind=kind, mapping=resolved)
    result.unmapped = [
        name for name in spec.required_names if name not in resolved and not _paired(spec, name)
    ]
    if result.unmapped:
        return result

    for number, row in enumerate(table.rows, start=1):
        parsed, problems = _row(row, spec, resolved, number)
        if parsed is None:
            result.skipped += 1
            result.problems.extend(problems)
            continue
        result.problems.extend(problems)
        result.rows.append(parsed)

    return result


def _paired(spec: Spec, name: str) -> bool:
    """A required field is satisfied if a partner column supplies it."""
    return any(f.negative_of == name for f in spec.fields)


def infer_mapping(table: Table, spec: Spec) -> dict[str, int]:
    """Match columns to fields by header text.

    Longer synonyms are preferred, so "transaction date" wins over "date" when
    both would match, and each column is claimed once.
    """
    headings = [_normalise(h) for h in table.headings()]
    if not any(headings):
        raise ColumnsNotIdentified(
            f"a {spec.title.lower()} needs a header row naming its columns"
        )

    mapping: dict[str, int] = {}
    claimed: set[int] = set()

    candidates = [
        (len(header), header, field_.name)
        for field_ in spec.fields
        for header in field_.headers
    ]
    for _, header, name in sorted(candidates, reverse=True):
        if name in mapping:
            continue
        for index, heading in enumerate(headings):
            if index in claimed or not heading:
                continue
            if _matches(heading, header):
                mapping[name] = index
                claimed.add(index)
                break
    return mapping


def _matches(heading: str, header: str) -> bool:
    """Does this column heading answer to this field synonym?

    Exact, or the synonym appearing in the heading as whole words. What is
    *not* allowed is the reverse -- the heading appearing inside the synonym --
    because that makes a column called "Voucher" match the synonym "voucher
    date" and quietly steal the reference column from the date field. The
    symptom is a required field reported as unmapped several columns away from
    the actual mistake.
    """
    if heading == header:
        return True
    words = heading.split()
    target = header.split()
    span = len(target)
    return any(words[i : i + span] == target for i in range(len(words) - span + 1))


def _normalise(heading: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch.isspace() else " " for ch in heading.lower())
    return " ".join(cleaned.split())


def _row(row, spec: Spec, mapping: dict[str, int], number: int):
    """Parse one row. Returns (values, problems); values is None if unusable."""
    values: dict = {}
    problems: list[Problem] = []
    blank = True

    for field_ in spec.fields:
        index = mapping.get(field_.name)
        raw = row.text(index).strip() if index is not None else ""
        if raw:
            blank = False

        if not raw:
            if field_.required and not field_.negative_of and not _paired(spec, field_.name):
                problems.append(Problem(number, field_.name, "is missing"))
                values[field_.name] = None
            else:
                values[field_.name] = _empty(field_)
            continue

        parsed, problem = _value(raw, field_, number)
        if problem:
            problems.append(problem)
        values[field_.name] = parsed

    if blank:
        return None, []

    # Collapse a debit/credit pair into one signed amount.
    for field_ in spec.fields:
        if not field_.negative_of:
            continue
        other = values.pop(field_.name, None)
        if other:
            base = values.get(field_.negative_of) or Decimal(0)
            values[field_.negative_of] = base - other

    if any(
        values.get(name) is None
        for name in spec.required_names
        if not _paired(spec, name)
    ):
        return None, problems
    return values, problems


def _empty(field_: Field_):
    if field_.type in (FieldType.AMOUNT, FieldType.QUANTITY):
        return Decimal(field_.default or 0)
    if field_.type is FieldType.FLAG:
        return _flag(field_.default)
    if field_.type in (FieldType.DATE, FieldType.TIMESTAMP):
        return None
    return field_.default


def _value(raw: str, field_: Field_, number: int):
    if field_.type in (FieldType.AMOUNT, FieldType.QUANTITY):
        amount = try_parse_amount(raw)
        if amount is None:
            return None, Problem(number, field_.name, f"is not a number: {raw[:40]!r}")
        return amount, None

    if field_.type is FieldType.DATE:
        parsed = parse_date(raw)
        if parsed is None:
            return None, Problem(number, field_.name, f"is not a date: {raw[:40]!r}")
        return parsed, None

    if field_.type is FieldType.TIMESTAMP:
        parsed = parse_timestamp(raw)
        if parsed is None:
            return None, Problem(number, field_.name, f"is not a date and time: {raw[:40]!r}")
        return parsed, None

    if field_.type is FieldType.FLAG:
        return _flag(raw), None

    return raw[:300], None


# Day-first is deliberate. Every jurisdiction this targets writes 03/07/2025 as
# the third of July, and reading it as the seventh of March silently moves
# transactions between periods.
_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%d/%m/%y",
    "%d-%b-%Y",
    "%d-%b-%y",
    "%Y/%m/%d",
)

_TIME_FORMATS = ("%H:%M:%S", "%H:%M", "%I:%M %p", "%I:%M:%S %p")


def parse_date(raw: str) -> date | None:
    text = raw.strip()
    if not text:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    # A spreadsheet cell read as a datetime arrives already parsed.
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        return None


def parse_timestamp(raw: str) -> datetime | None:
    text = raw.strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        pass

    for date_format in _DATE_FORMATS:
        for time_format in _TIME_FORMATS:
            try:
                return datetime.strptime(text, f"{date_format} {time_format}")
            except ValueError:
                continue

    # A date with no time is a legitimate posting timestamp at midnight, but
    # midnight then looks like an out-of-hours posting to the anomaly rules, so
    # it is placed mid-morning instead of being invented as 00:00.
    only_date = parse_date(text)
    return datetime.combine(only_date, datetime.min.time().replace(hour=10)) if only_date else None


def _flag(raw: str) -> bool:
    return str(raw).strip().casefold() in {
        "y", "yes", "true", "1", "t", "filer", "active", "company",
    }


def serialise(rows: list[dict]) -> list[dict]:
    """Make parsed rows JSON-storable without losing precision."""
    out = []
    for row in rows:
        record = {}
        for key, value in row.items():
            if isinstance(value, Decimal):
                record[key] = str(value)
            elif isinstance(value, datetime):
                record[key] = value.isoformat()
            elif isinstance(value, date):
                record[key] = value.isoformat()
            else:
                record[key] = value
        out.append(record)
    return out


def deserialise(rows: list[dict], kind: Kind) -> list[dict]:
    spec = SPECS[kind]
    out = []
    for row in rows:
        record = {}
        for field_ in spec.fields:
            if field_.negative_of:
                continue
            raw = row.get(field_.name)
            if raw is None:
                record[field_.name] = None
            elif field_.type in (FieldType.AMOUNT, FieldType.QUANTITY):
                record[field_.name] = Decimal(str(raw))
            elif field_.type is FieldType.DATE:
                record[field_.name] = date.fromisoformat(raw)
            elif field_.type is FieldType.TIMESTAMP:
                record[field_.name] = datetime.fromisoformat(raw)
            else:
                record[field_.name] = raw
        out.append(record)
    return out
