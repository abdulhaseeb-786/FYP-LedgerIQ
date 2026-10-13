import pytest

from ledgeriq.coa import LexicalMatcher, load, normalise
from ledgeriq.coa.text import tokenise
from ledgeriq.ledger import Account, Element, TrialBalance, TrialBalanceLine
from ledgeriq.money import money


@pytest.fixture(scope="module")
def taxonomy():
    return load()


@pytest.fixture(scope="module")
def matcher(taxonomy):
    # Lexical only: the tests must run on a machine with no torch and no weights.
    return LexicalMatcher(taxonomy)


def chart(rows) -> TrialBalance:
    tb = TrialBalance(period_label="FY2025")
    for code, name, balance in rows:
        tb.lines.append(TrialBalanceLine(Account(code, name), money(balance)))
    return tb


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Accum. Depn - Furn & Fixt.", ["accumulated", "depreciation", "furniture", "fixture"]),
        ("A/C Receivable - Local", ["account", "receivable", "local"]),
        ("MCB Bank Current A/C 0123", ["mcb", "bank", "current", "account"]),
        ("Elect. & Utilities", ["electricity", "utility"]),
    ],
)
def test_abbreviations_are_expanded_before_matching(raw, expected):
    assert tokenise(raw) == expected


@pytest.mark.parametrize(
    "name,expected_line",
    [
        ("Cash In Hand - Head Office", "BS.CA.CASH"),
        ("A/C Receivable - Local", "BS.CA.TRADE_DEBTS"),
        ("Sundry Creditors", "BS.CL.TRADE_PAYABLES"),
        ("Furniture & Fixt.", "BS.NCA.PPE"),
        ("Accum. Depreciation - Furniture", "BS.NCA.ACC_DEP"),
        ("Paid Up Capital", "BS.EQ.SHARE_CAPITAL"),
        ("Local Sales", "PL.REVENUE"),
        ("Auditors Remuneration", "PL.ADMIN"),
        ("Staff Gratuity Payable", "BS.NCL.DEFERRED_LIAB"),
    ],
)
def test_common_client_wordings_reach_the_right_statutory_line(matcher, name, expected_line):
    top = matcher.rank(name, top_k=1)
    assert top and top[0].line.code == expected_line


def test_short_keywords_do_not_act_as_magnets(matcher):
    # token_set_ratio scores this a perfect match against "tax receivable";
    # IDF weighting is what stops it.
    ranked = matcher.rank("A/C Receivable - Local", top_k=3)
    assert ranked[0].line.code == "BS.CA.TRADE_DEBTS"
    assert "BS.CA.TAX_REFUNDABLE" not in [c.line.code for c in ranked[:1]]


def test_unknown_vocabulary_is_left_unresolved_rather_than_guessed(taxonomy, matcher):
    result = normalise(
        chart([("6030", "Zibber Allowance", "5000")]), taxonomy=taxonomy, matcher=matcher
    )
    assert result.unresolved
    assert result.decisions[0].line_code is None


def test_credit_balance_on_a_bank_account_becomes_an_overdraft(taxonomy, matcher):
    result = normalise(
        chart([("1020", "MCB Bank Current A/C 0123", "-88000")]),
        taxonomy=taxonomy,
        matcher=matcher,
    )
    decision = result.decisions[0]
    assert decision.line_code == "BS.CL.SHORT_TERM_BORROWING"
    assert decision.polarity_note
    assert result.trial_balance.lines[0].account.element is Element.LIABILITY


def test_debit_balance_on_a_bank_account_stays_an_asset(taxonomy, matcher):
    result = normalise(
        chart([("1020", "MCB Bank Current A/C 0123", "88000")]),
        taxonomy=taxonomy,
        matcher=matcher,
    )
    assert result.decisions[0].line_code == "BS.CA.CASH"
    assert not result.decisions[0].polarity_note


def test_polarity_does_not_fire_where_no_destination_is_defined(taxonomy, matcher):
    # A credit balance on an expense account is an error to report, not a
    # reclassification to invent.
    result = normalise(
        chart([("6010", "Electricity Expense", "-5000")]), taxonomy=taxonomy, matcher=matcher
    )
    assert not result.decisions[0].polarity_note


def test_code_prefix_prior_only_breaks_ties_it_does_not_overrule_text(taxonomy, matcher):
    rows = [
        ("1010", "Cash In Hand", "45000"),
        ("1020", "Cash At Bank", "88000"),
        ("1050", "A/C Receivable", "312000"),
        # Sits in the asset block but is unmistakably revenue by name.
        ("1090", "Local Sales", "-640000"),
    ]
    result = normalise(chart(rows), taxonomy=taxonomy, matcher=matcher)
    by_code = {d.account_code: d for d in result.decisions}
    assert by_code["1090"].line_code == "PL.REVENUE"


def test_subtotal_rows_are_not_classified(taxonomy, matcher):
    tb = chart([("1010", "Cash In Hand", "45000")])
    tb.lines.append(
        TrialBalanceLine(Account("1099", "Total current assets"), money("45000"), is_subtotal=True)
    )
    result = normalise(tb, taxonomy=taxonomy, matcher=matcher)
    assert len(result.decisions) == 1


def test_taxonomy_cross_references_resolve(taxonomy):
    codes = {line.code for line in taxonomy}
    for line in taxonomy:
        assert line.rolls_into in codes or line.rolls_into is None
        assert line.flip_to in codes or line.flip_to is None
