from decimal import Decimal

import pytest

from ledgeriq.money import (
    AmountParseError,
    balances,
    fmt,
    is_nil,
    money,
    parse_amount,
    total,
    try_parse_amount,
)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("1,234.56", "1234.56"),
        ("(1,234.56)", "-1234.56"),
        ("Rs. 88,000", "88000.00"),
        ("PKR 1 234.50", "1234.50"),
        ("12,000 CR", "-12000.00"),
        ("12,000 Dr.", "12000.00"),
        ("-500", "-500.00"),
        ("(500) CR", "500.00"),
    ],
)
def test_parses_amounts_as_printed(raw, expected):
    assert parse_amount(raw) == Decimal(expected)


@pytest.mark.parametrize("dash", ["-", "--", "–", "—", "‑"])
def test_accounting_dash_is_nil_not_missing(dash):
    assert parse_amount(dash) == Decimal("0.00")


@pytest.mark.parametrize("raw", ["", "   ", "n/a", "1.2.3", "abc"])
def test_unreadable_cells_raise_rather_than_defaulting_to_zero(raw):
    with pytest.raises(AmountParseError):
        parse_amount(raw)


def test_floats_are_rejected_outright():
    with pytest.raises(TypeError):
        money(1234.56)


def test_decimal_arithmetic_holds_where_float_would_drift():
    total = money("0.10") + money("0.20")
    assert total == money("0.30")
    assert is_nil(total - money("0.30"))


def test_rendering_matches_statement_conventions():
    assert fmt(money("1234.5")) == "1,234.50"
    assert fmt(money("-1234.5")) == "(1,234.50)"
    assert fmt(money("0")) == "-"


# --- Cells that are syntactically valid Decimals but are not money -----------


@pytest.mark.parametrize(
    "raw",
    ["nan", "NaN", "-nan", "snan", "(nan)", "nan CR", "inf", "Infinity", "-Infinity"],
)
def test_not_a_number_is_unreadable_rather_than_a_figure(raw):
    """`Decimal` accepts these; a financial document does not contain them.

    NaN is the one that matters. It survives `quantise` untouched, so before
    this check it left the parser looking like an ordinary figure and poisoned
    every total it reached. Worse, every comparison against NaN is false, so a
    trial balance carrying one reported "does not balance" with nothing on
    screen to explain why -- the exact silent-corruption failure the parser
    exists to prevent.
    """
    with pytest.raises(AmountParseError):
        parse_amount(raw)


@pytest.mark.parametrize("raw", ["1e999999", "-1e999999"])
def test_an_exponent_beyond_the_context_is_a_parse_failure(raw):
    """It constructs but cannot be quantised.

    The failure used to escape as a bare `InvalidOperation`, which is not what
    `parse_amount` documents and not what `try_parse_amount` catches.
    """
    with pytest.raises(AmountParseError):
        parse_amount(raw)


@pytest.mark.parametrize(
    "raw", ["nan", "inf", "-Infinity", "snan", "1e999999", "not a number", "", "  "]
)
def test_try_parse_never_raises_whatever_the_cell_says(raw):
    """Its entire contract is to answer None instead of raising.

    A caller reading ten thousand scanned cells relies on that; an escaping
    exception takes the whole ingest down on one bad cell.
    """
    assert try_parse_amount(raw) is None


def test_a_poisoned_cell_cannot_reach_a_total():
    """The guarantee this is really protecting, stated end to end."""
    readable = [try_parse_amount(cell) for cell in ("1,000.00", "nan", "500.00")]
    assert readable[1] is None

    kept = [amount for amount in readable if amount is not None]
    assert total(kept) == Decimal("1500.00")
    assert balances(total(kept), Decimal("1500.00"))
