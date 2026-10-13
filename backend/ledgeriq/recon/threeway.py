"""Module 6 -- three-way matching.

Supplier invoice against purchase order against goods received note. The
textbook version is a lookup; the real version is not, for three reasons that
each break a naive comparison:

* Deliveries are partial. One order is received in four instalments and
  invoiced in two, and no document lines up with any other.
* Units of measure differ. Ordered in cartons, delivered in cartons, invoiced
  in pieces. Comparing the quantity fields directly gives a variance of several
  thousand percent on a perfectly correct transaction.
* Descriptions are written independently by three parties.

So quantities are converted to a base unit before anything is compared, and the
line pairing itself is left to the same set-packing solver Module 4 uses --
with a cost function built on description similarity and unit price rather than
on amount equality, because the amounts are precisely what is in question.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from decimal import Decimal

from rapidfuzz import fuzz

from ..money import ZERO, quantise
from .core import Entry, Matching, build_candidates, solve

# How far a unit price may drift before it is a variance rather than rounding.
PRICE_TOLERANCE = Decimal("0.01")

# A line has to look this much like its counterpart to be paired at all.
PAIRING_THRESHOLD = 0.45

WEIGHT_DESCRIPTION = 0.6
WEIGHT_PRICE = 0.4


class Verdict(enum.StrEnum):
    MATCHED = "matched"
    PARTIAL_DELIVERY = "partial delivery"
    OVER_DELIVERED = "over delivered"
    PRICE_VARIANCE = "price variance"
    NOT_ORDERED = "not ordered"
    NOT_RECEIVED = "not received"
    NOT_INVOICED = "not invoiced"


# Conversions to the base unit. Held as data because they are a property of the
# client's catalogue, not of the algorithm.
DEFAULT_UNITS = {
    "each": Decimal(1),
    "piece": Decimal(1),
    "pcs": Decimal(1),
    "unit": Decimal(1),
    "dozen": Decimal(12),
    "carton": Decimal(24),
    "box": Decimal(24),
    "case": Decimal(24),
    "pallet": Decimal(480),
}


@dataclass(frozen=True, slots=True)
class LineItem:
    ref: str
    description: str
    quantity: Decimal
    unit: str
    unit_price: Decimal
    document: str = ""

    def base_quantity(self, units: dict[str, Decimal] = None) -> Decimal:
        factor = (units or DEFAULT_UNITS).get(self.unit.lower().rstrip("s"), Decimal(1))
        return quantise(self.quantity * factor, Decimal("0.0001"))

    def base_unit_price(self, units: dict[str, Decimal] = None) -> Decimal:
        factor = (units or DEFAULT_UNITS).get(self.unit.lower().rstrip("s"), Decimal(1))
        return quantise(self.unit_price / factor, Decimal("0.0001"))

    @property
    def line_total(self) -> Decimal:
        return quantise(self.quantity * self.unit_price)


@dataclass(slots=True)
class MatchRow:
    description: str
    verdict: Verdict
    ordered: Decimal = ZERO
    received: Decimal = ZERO
    invoiced: Decimal = ZERO
    order_price: Decimal | None = None
    invoice_price: Decimal | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def quantity_variance(self) -> Decimal:
        return quantise(self.invoiced - self.received, Decimal("0.0001"))

    @property
    def price_variance(self) -> Decimal | None:
        if self.order_price is None or self.invoice_price is None:
            return None
        return quantise(self.invoice_price - self.order_price, Decimal("0.0001"))

    @property
    def value_variance(self) -> Decimal:
        """What the discrepancy is worth, which is what a reviewer triages on."""
        price = self.invoice_price or ZERO
        quantity_effect = self.quantity_variance * price
        price_effect = (self.price_variance or ZERO) * self.invoiced
        return quantise(quantity_effect + price_effect)

    @property
    def is_clean(self) -> bool:
        return self.verdict is Verdict.MATCHED


@dataclass(slots=True)
class ThreeWayResult:
    rows: list[MatchRow] = field(default_factory=list)
    invoice_to_order: Matching | None = None
    invoice_to_receipt: Matching | None = None

    @property
    def exceptions(self) -> list[MatchRow]:
        return [row for row in self.rows if not row.is_clean]

    @property
    def total_variance(self) -> Decimal:
        return quantise(sum((row.value_variance for row in self.rows), ZERO))

    @property
    def clean_rate(self) -> float:
        if not self.rows:
            return 1.0
        return sum(1 for row in self.rows if row.is_clean) / len(self.rows)


def match(
    invoice: list[LineItem],
    order: list[LineItem],
    receipt: list[LineItem],
    *,
    units: dict[str, Decimal] | None = None,
    price_tolerance: Decimal = PRICE_TOLERANCE,
) -> ThreeWayResult:
    """Pair invoice lines to order and goods received lines, then compare."""
    units = units or DEFAULT_UNITS

    to_order = _pair(invoice, order, units)
    to_receipt = _pair(invoice, receipt, units)

    order_by_ref = {line.ref: line for line in order}
    receipt_by_ref = {line.ref: line for line in receipt}

    result = ThreeWayResult(invoice_to_order=to_order, invoice_to_receipt=to_receipt)

    for line in invoice:
        ordered_lines = _counterparts(to_order, line.ref, order_by_ref)
        received_lines = _counterparts(to_receipt, line.ref, receipt_by_ref)
        result.rows.append(
            _compare(line, ordered_lines, received_lines, units, price_tolerance)
        )

    result.rows.extend(_stranded(order, to_order, Verdict.NOT_INVOICED, units, "order"))
    result.rows.extend(_stranded(receipt, to_receipt, Verdict.NOT_INVOICED, units, "receipt"))
    return result


def _pair(invoice: list[LineItem], other: list[LineItem], units) -> Matching:
    def entries(lines):
        return [
            Entry(ref=line.ref, amount=line.base_quantity(units), description=line.description)
            for line in lines
        ]

    left, right = entries(invoice), entries(other)
    index = {line.ref: line for line in other}
    invoice_index = {line.ref: line for line in invoice}

    def score(mine: list[Entry], others: list[Entry]):
        ours = invoice_index[mine[0].ref]
        theirs = [index[entry.ref] for entry in others]
        similarity = min(
            fuzz.token_set_ratio(ours.description.lower(), line.description.lower()) / 100
            for line in theirs
        )
        if similarity < 0.35:
            return None

        value = WEIGHT_DESCRIPTION * similarity
        prices = [line.base_unit_price(units) for line in theirs if line.unit_price]
        if prices and ours.unit_price:
            ours_price = ours.base_unit_price(units)
            drift = max(
                abs(price - ours_price) / max(ours_price, Decimal("0.01")) for price in prices
            )
            value += WEIGHT_PRICE * float(max(Decimal(0), Decimal(1) - drift))
        else:
            value += WEIGHT_PRICE * 0.5
        return value, [f"description {similarity:.0%} similar"]

    # Quantities are allowed to disagree -- that is the variance being measured
    # -- so grouping cannot be driven by sums. Pairing is one-to-one here and
    # partial deliveries are handled by comparing totals afterwards.
    candidates = build_candidates(
        left, right, score, threshold=PAIRING_THRESHOLD, allow_splits=False
    )
    return solve(left, right, candidates)


def _counterparts(matching: Matching, ref: str, index: dict[str, LineItem]) -> list[LineItem]:
    found = matching.for_left(ref)
    if found is None:
        return []
    return [index[other] for other in found.right if other in index]


def _compare(
    line: LineItem,
    ordered: list[LineItem],
    received: list[LineItem],
    units,
    price_tolerance: Decimal,
) -> MatchRow:
    invoiced_quantity = line.base_quantity(units)
    ordered_quantity = quantise(
        sum((item.base_quantity(units) for item in ordered), ZERO), Decimal("0.0001")
    )
    received_quantity = quantise(
        sum((item.base_quantity(units) for item in received), ZERO), Decimal("0.0001")
    )

    row = MatchRow(
        description=line.description,
        verdict=Verdict.MATCHED,
        ordered=ordered_quantity,
        received=received_quantity,
        invoiced=invoiced_quantity,
        order_price=ordered[0].base_unit_price(units) if ordered else None,
        invoice_price=line.base_unit_price(units),
    )

    if not ordered:
        row.verdict = Verdict.NOT_ORDERED
        row.notes.append("no purchase order line corresponds to this invoice line")
        return row
    if not received:
        row.verdict = Verdict.NOT_RECEIVED
        row.notes.append("invoiced but no goods received note found")
        return row

    if line.unit.lower() != ordered[0].unit.lower():
        row.notes.append(
            f"ordered in {ordered[0].unit}, invoiced in {line.unit}; compared in base units"
        )

    if invoiced_quantity > received_quantity:
        row.verdict = Verdict.OVER_DELIVERED
        row.notes.append(
            f"invoiced {invoiced_quantity} against {received_quantity} received"
        )
    elif invoiced_quantity < received_quantity:
        row.verdict = Verdict.PARTIAL_DELIVERY
        row.notes.append(
            f"{quantise(received_quantity - invoiced_quantity, Decimal('0.0001'))}"
            " received but not yet invoiced"
        )

    variance = row.price_variance
    if variance is not None and abs(variance) > price_tolerance:
        # A price overcharge outranks a quantity timing difference: one is an
        # error to recover, the other resolves itself next month.
        row.verdict = Verdict.PRICE_VARIANCE
        row.notes.append(
            f"invoiced at {row.invoice_price} against {row.order_price} ordered"
        )

    return row


def _stranded(
    lines: list[LineItem], matching: Matching, verdict: Verdict, units, source: str
) -> list[MatchRow]:
    matched = matching.matched_right
    rows = []
    for line in lines:
        if line.ref in matched:
            continue
        quantity = line.base_quantity(units)
        row = MatchRow(description=line.description, verdict=verdict)
        if source == "order":
            row.ordered = quantity
            row.order_price = line.base_unit_price(units)
            row.notes.append("ordered but not invoiced")
        else:
            row.received = quantity
            row.notes.append("received but not invoiced")
        rows.append(row)
    return rows
