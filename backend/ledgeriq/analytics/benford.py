"""Benford's Law testing, with the guards the method actually requires.

Two failure modes make a naive implementation worse than useless, and both are
handled explicitly:

* **Too few records.** Below a few hundred transactions the first-digit
  distribution is noise, and a conformity test on forty journal entries will
  produce an impressive-looking deviation chart that means nothing. The test
  refuses rather than reporting.

* **Chi-square on a large population.** Chi-square is sensitive to sample size:
  on fifty thousand transactions it rejects conformity for deviations far too
  small to be interesting, and an auditor who follows it investigates every
  ledger they ever test. Nigrini's mean absolute deviation does not have that
  property, so MAD is the primary measure and chi-square is reported alongside
  it for completeness rather than used as the trigger.

Conformity is also not evidence of honesty and non-conformity is not evidence
of fraud. This produces a direction to look in, which is what ISA 240 asks for.
"""

from __future__ import annotations

import enum
import math
from dataclasses import dataclass, field
from decimal import Decimal

# Below this the distribution is not stable enough to say anything.
MINIMUM_SAMPLE = 300

# Nigrini's conformity bands for the first-digit test.
MAD_THRESHOLDS = (
    (0.006, "close conformity"),
    (0.012, "acceptable conformity"),
    (0.015, "marginally acceptable conformity"),
)

EXPECTED = {digit: math.log10(1 + 1 / digit) for digit in range(1, 10)}


class Conformity(enum.StrEnum):
    CLOSE = "close conformity"
    ACCEPTABLE = "acceptable conformity"
    MARGINAL = "marginally acceptable conformity"
    NON_CONFORMING = "non-conforming"
    INSUFFICIENT_DATA = "insufficient data"


@dataclass(slots=True)
class DigitRow:
    digit: int
    observed: int
    expected_proportion: float
    observed_proportion: float
    total: int

    @property
    def expected_count(self) -> float:
        return self.expected_proportion * self.total

    @property
    def deviation(self) -> float:
        return self.observed_proportion - self.expected_proportion

    @property
    def excess(self) -> int:
        """How many more records start with this digit than should. The figure
        an auditor scopes a sample from."""
        return round(self.observed - self.expected_count)


@dataclass(slots=True)
class BenfordResult:
    sample_size: int
    rows: list[DigitRow] = field(default_factory=list)
    mad: float = 0.0
    chi_square: float = 0.0
    conformity: Conformity = Conformity.INSUFFICIENT_DATA
    note: str = ""

    @property
    def is_usable(self) -> bool:
        return self.conformity is not Conformity.INSUFFICIENT_DATA

    @property
    def is_conforming(self) -> bool:
        return self.conformity in (
            Conformity.CLOSE,
            Conformity.ACCEPTABLE,
            Conformity.MARGINAL,
        )

    @property
    def most_overrepresented(self) -> DigitRow | None:
        if not self.rows:
            return None
        return max(self.rows, key=lambda row: row.deviation)

    # The 5% critical value for chi-square on eight degrees of freedom.
    @property
    def chi_square_critical(self) -> float:
        return 15.507


def first_digit(value: Decimal) -> int | None:
    """Leading significant digit, ignoring sign, decimal point and zeros."""
    for character in str(abs(value)):
        if character in "123456789":
            return int(character)
    return None


def test(amounts, *, minimum_sample: int = MINIMUM_SAMPLE) -> BenfordResult:
    digits = [d for d in (first_digit(amount) for amount in amounts) if d is not None]
    sample = len(digits)

    if sample < minimum_sample:
        return BenfordResult(
            sample_size=sample,
            note=(
                f"{sample} usable amounts is below the {minimum_sample} needed for the "
                "first-digit distribution to be meaningful; no conclusion drawn"
            ),
        )

    counts = {digit: digits.count(digit) for digit in range(1, 10)}
    rows = [
        DigitRow(
            digit=digit,
            observed=counts[digit],
            expected_proportion=EXPECTED[digit],
            observed_proportion=counts[digit] / sample,
            total=sample,
        )
        for digit in range(1, 10)
    ]

    mad = sum(abs(row.deviation) for row in rows) / 9
    chi_square = sum(
        (row.observed - row.expected_count) ** 2 / row.expected_count for row in rows
    )

    result = BenfordResult(
        sample_size=sample,
        rows=rows,
        mad=mad,
        chi_square=chi_square,
        conformity=_conformity(mad),
    )
    if chi_square > result.chi_square_critical and result.is_conforming:
        result.note = (
            "Chi-square rejects conformity but the mean absolute deviation does not. "
            "On a population this size chi-square is oversensitive; the deviation "
            "measure is the one to act on."
        )
    return result


def _conformity(mad: float) -> Conformity:
    for threshold, label in MAD_THRESHOLDS:
        if mad <= threshold:
            return Conformity(label)
    return Conformity.NON_CONFORMING
