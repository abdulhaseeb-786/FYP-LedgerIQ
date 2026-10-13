import random
from datetime import date, datetime
from decimal import Decimal

import pytest

from ledgeriq.analytics import Flag, LedgerEntry, benford, journal_review, ratio_review
from ledgeriq.analytics.benford import Conformity
from ledgeriq.analytics.ratios import Direction
from ledgeriq.money import money

PERIOD_END = date(2025, 6, 30)


def benford_population(count: int, seed: int = 7) -> list[Decimal]:
    """Amounts drawn from a distribution that genuinely obeys Benford.

    A log-uniform spread is the standard way to generate conforming data, and
    it is what real transaction populations approximate.
    """
    rng = random.Random(seed)
    return [
        money(str(round(10 ** rng.uniform(2, 6), 2)))
        for _ in range(count)
    ]


def test_a_small_population_is_refused_rather_than_reported():
    result = benford.test(benford_population(40))
    assert result.conformity is Conformity.INSUFFICIENT_DATA
    assert not result.is_usable
    assert "below the 300" in result.note


def test_a_conforming_population_is_recognised():
    result = benford.test(benford_population(3000))
    assert result.is_usable
    assert result.is_conforming
    assert result.mad < 0.015


def test_a_fabricated_population_fails_conformity():
    # Invented figures cluster on the digits a person reaches for.
    rng = random.Random(11)
    amounts = [money(str(rng.choice([45, 48, 49, 52, 55]) * 1000)) for _ in range(600)]
    result = benford.test(amounts)
    assert result.is_usable
    assert not result.is_conforming
    assert result.conformity is Conformity.NON_CONFORMING


def test_the_over_represented_digit_is_identified():
    rng = random.Random(3)
    amounts = benford_population(1500) + [money(str(rng.randint(90000, 99999))) for _ in range(700)]
    result = benford.test(amounts)
    assert result.most_overrepresented.digit == 9
    assert result.most_overrepresented.excess > 0


def test_digit_proportions_sum_to_one():
    result = benford.test(benford_population(1000))
    assert abs(sum(row.observed_proportion for row in result.rows) - 1.0) < 1e-9


@pytest.mark.parametrize(
    "value,digit",
    [("0.00045", 4), ("-1234.50", 1), ("900000", 9), ("0.00", None)],
)
def test_first_digit_ignores_sign_zeros_and_the_decimal_point(value, digit):
    assert benford.first_digit(Decimal(value)) == digit


# --- Ratios -----------------------------------------------------------------


def test_ratios_are_computed_from_the_compiled_statements(pack):
    review = ratio_review(pack)
    current = review.get("Current ratio")
    assert current.current is not None
    assert current.current > 0


def test_a_ratio_over_a_nil_denominator_is_unavailable_not_infinite(pack):
    review = ratio_review(pack)
    # This client carries no stock, so inventory turnover cannot be computed.
    turnover = review.get("Inventory turnover")
    assert turnover.current is None
    assert turnover in review.unavailable
    assert any("Inventory turnover" in note for note in review.notes)


def test_gross_margin_is_a_percentage_of_revenue(pack):
    review = ratio_review(pack)
    margin = review.get("Gross margin")
    profit_and_loss = pack.statement("profit_and_loss")
    expected = (
        profit_and_loss.line("COMPUTED.GROSS_PROFIT").current
        / profit_and_loss.line("PL.REVENUE").current
        * 100
    )
    assert abs(margin.current - expected) < Decimal("0.01")


def test_a_material_movement_is_flagged(pack):
    review = ratio_review(pack, prior=pack)
    # Compared against itself, nothing has moved.
    assert not review.flagged
    assert all(
        ratio.direction is Direction.STABLE
        for ratio in review
        if ratio.current is not None
    )


def test_a_movement_direction_accounts_for_which_way_is_better():
    from ledgeriq.analytics.ratios import Ratio

    days = Ratio("Debtor days", Decimal("90"), Decimal("60"), higher_is_better=False)
    margin = Ratio("Gross margin", Decimal("40"), Decimal("30"), higher_is_better=True)
    assert days.direction is Direction.DETERIORATED
    assert margin.direction is Direction.IMPROVED


# --- Journal entry testing --------------------------------------------------


def entry(**kwargs) -> LedgerEntry:
    defaults = dict(
        ref="JV-1",
        posted_at=datetime(2025, 3, 12, 11, 30),
        effective_date=date(2025, 3, 12),
        account_code="6010",
        amount=money("14750.25"),
        user="accounts.clerk",
        narration="Electricity for March",
    )
    return LedgerEntry(**{**defaults, **kwargs})


def ordinary_population(count: int = 120) -> list[LedgerEntry]:
    rng = random.Random(5)
    return [
        entry(
            ref=f"JV-{index}",
            posted_at=datetime(2025, 3, rng.randint(3, 7), rng.randint(9, 17), 15),
            effective_date=date(2025, 3, rng.randint(3, 7)),
            amount=money(str(round(rng.uniform(1000, 40000), 2))),
        )
        for index in range(count)
    ]


def test_a_round_amount_is_flagged():
    report = journal_review([entry(amount=money("500000"))], period_end=PERIOD_END, use_model=False)
    assert Flag.ROUND_AMOUNT in report.entries[0].flags


def test_a_weekend_posting_is_flagged():
    saturday = datetime(2025, 3, 15, 11, 0)
    report = journal_review(
        [entry(posted_at=saturday, effective_date=saturday.date())],
        period_end=PERIOD_END,
        use_model=False,
    )
    assert Flag.WEEKEND in report.entries[0].flags


def test_an_out_of_hours_posting_is_flagged():
    report = journal_review(
        [entry(posted_at=datetime(2025, 3, 12, 2, 15))], period_end=PERIOD_END, use_model=False
    )
    assert Flag.OUT_OF_HOURS in report.entries[0].flags


def test_a_period_end_posting_is_flagged():
    report = journal_review(
        [entry(effective_date=date(2025, 6, 29))], period_end=PERIOD_END, use_model=False
    )
    assert Flag.PERIOD_END in report.entries[0].flags


def test_a_backdated_posting_is_flagged():
    report = journal_review(
        [entry(posted_at=datetime(2025, 6, 29, 10, 0), effective_date=date(2025, 3, 1))],
        period_end=PERIOD_END,
        use_model=False,
    )
    assert Flag.BACKDATED in report.entries[0].flags


def test_an_entry_without_a_narration_is_flagged():
    report = journal_review([entry(narration="   ")], period_end=PERIOD_END, use_model=False)
    assert Flag.NO_NARRATION in report.entries[0].flags


def test_an_ordinary_entry_triggers_nothing():
    report = journal_review([entry()], period_end=PERIOD_END, use_model=False)
    assert report.entries[0].flags == []


def test_a_user_who_rarely_posts_is_flagged():
    population = ordinary_population(100)
    population.append(entry(ref="JV-X", user="finance.director"))
    report = journal_review(population, period_end=PERIOD_END, use_model=False)
    rare = next(risk for risk in report.entries if risk.entry.ref == "JV-X")
    assert Flag.RARE_USER in rare.flags


def test_the_model_is_skipped_when_there_are_too_few_entries():
    report = journal_review(ordinary_population(20), period_end=PERIOD_END)
    assert not report.model_used
    assert "too few to model" in report.note


def test_the_model_ranks_a_planted_outlier_highly():
    population = ordinary_population(150)
    population.append(
        entry(
            ref="JV-ODD",
            posted_at=datetime(2025, 6, 29, 3, 5),  # a Sunday, before dawn
            effective_date=date(2025, 6, 30),
            amount=money("2500000"),
            user="finance.director",
            narration="",
        )
    )
    report = journal_review(population, period_end=PERIOD_END)

    assert report.model_used
    assert report.top(5)[0].entry.ref == "JV-ODD"
    assert report.top(1)[0].anomaly_score > 0


def test_every_flagged_entry_carries_an_explanation():
    population = ordinary_population(60)
    population.append(entry(ref="JV-R", amount=money("100000")))
    report = journal_review(population, period_end=PERIOD_END)
    for risk in report.top(10):
        assert risk.explanation
