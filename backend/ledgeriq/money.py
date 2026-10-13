"""Monetary arithmetic.

Every figure that ends up in a statement passes through here. Floats are never
used for money anywhere in the codebase -- the whole parity guarantee falls
apart the moment 0.1 + 0.2 shows up in a balance check.
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# Two decimal places is the reporting precision. Intermediate schedules
# (depreciation, amortisation) keep more and are quantised on posting.
CENTS = Decimal("0.01")
ZERO = Decimal("0.00")

# Tolerance for "this balances". Anything at or below is treated as rounding
# noise introduced by the source document itself, not an extraction error.
PARITY_TOLERANCE = Decimal("0.01")

_STRIP = re.compile(r"[\s, '`]|(?:PKR|RS\.?|USD|\$|€|£)", re.IGNORECASE)
_TRAILING_SIGN = re.compile(r"(CR|DR)\.?$", re.IGNORECASE)
# An accounting dash means "nil", not "missing". Covers hyphen, en/em dash and
# the figure dash that scanners love to emit.
_DASHES = {"-", "--", "‐", "‑", "‒", "–", "—", ""}


class AmountParseError(ValueError):
    pass


def money(value) -> Decimal:
    """Coerce to a 2dp Decimal. Accepts Decimal, int, str -- never float."""
    if isinstance(value, float):
        raise TypeError("floats are not accepted as money; pass a str or Decimal")
    if isinstance(value, Decimal):
        return quantise(value)
    if isinstance(value, int):
        return quantise(Decimal(value))
    return parse_amount(str(value))


def quantise(value: Decimal, places: Decimal = CENTS) -> Decimal:
    return value.quantize(places, rounding=ROUND_HALF_UP)


def parse_amount(raw: str) -> Decimal:
    """Parse a cell as printed on a financial document.

    Handles parenthetical negatives, accounting dashes, thousands separators,
    currency prefixes and trailing CR/DR markers. Raises on anything else --
    silently returning zero for an unreadable cell is how you lose a liability.
    """
    if raw is None:
        raise AmountParseError("empty cell")

    text = raw.strip()
    if not text:
        raise AmountParseError("empty cell")

    negative = False

    # Order matters: a cell can carry both a bracket and a CR marker, and the
    # marker sits outside the bracket.
    sign_marker = _TRAILING_SIGN.search(text)
    if sign_marker:
        if sign_marker.group(1).upper() == "CR":
            negative = True
        text = _TRAILING_SIGN.sub("", text).strip()

    if text.startswith("(") and text.endswith(")"):
        negative = not negative
        text = text[1:-1].strip()

    if text.startswith("-"):
        negative = not negative
        text = text[1:].strip()
    elif text.startswith("+"):
        text = text[1:].strip()

    text = _STRIP.sub("", text)

    if text in _DASHES:
        return ZERO

    try:
        amount = Decimal(text)
    except InvalidOperation as exc:
        raise AmountParseError(f"cannot read {raw!r} as an amount") from exc

    # `Decimal` accepts more than a financial document can contain. "NaN" and
    # "Infinity" both construct happily, and NaN is the dangerous one: it
    # survives `quantise` untouched, so it would leave here looking like a
    # figure. It then poisons every total it reaches -- and because *every*
    # comparison against NaN is false, `balances()` and `is_nil()` both answer
    # "no" for a trial balance that is otherwise perfect, with nothing on
    # screen to say why. A cell reading "nan" is unreadable, and unreadable is
    # what the caller has to be told.
    if not amount.is_finite():
        raise AmountParseError(f"cannot read {raw!r} as an amount")

    try:
        return quantise(-amount if negative else amount)
    except InvalidOperation as exc:
        # An exponent past the context's limit -- "1e999999" -- constructs but
        # cannot be quantised. Raised as a parse failure so it travels the same
        # path as any other unreadable cell instead of escaping as a bare
        # arithmetic error that `try_parse_amount` does not catch.
        raise AmountParseError(f"{raw!r} is too large to be a monetary amount") from exc


def try_parse_amount(raw: str) -> Decimal | None:
    try:
        return parse_amount(raw)
    except (AmountParseError, TypeError):
        return None


def total(values) -> Decimal:
    out = ZERO
    for v in values:
        out += v
    return quantise(out)


def balances(left: Decimal, right: Decimal, tolerance: Decimal = PARITY_TOLERANCE) -> bool:
    return abs(left - right) <= tolerance


def is_nil(value: Decimal, tolerance: Decimal = PARITY_TOLERANCE) -> bool:
    return abs(value) <= tolerance


def fmt(value: Decimal) -> str:
    """Render the way a statement prints it: negatives in brackets, nil as a dash."""
    value = quantise(value)
    if value == 0:
        return "-"
    if value < 0:
        return f"({-value:,.2f})"
    return f"{value:,.2f}"
