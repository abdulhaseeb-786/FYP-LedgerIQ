"""Effective-dated statutory rate tables.

The only interesting thing this file does is refuse to answer "what is the
rate" without being told *when*. A withholding review covers a whole year, a
Finance Act lands in the middle of one, and a reviewer re-running last year's
computation needs last year's rates. Resolving by date rather than by "latest"
is what makes the module usable more than twelve months after it was written.
"""

from __future__ import annotations

import functools
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import yaml

from ..paths import bundled_data

RATES_DIR = bundled_data() / "tax"
DEFAULT_JURISDICTION = "pakistan"


class RateNotFound(LookupError):
    pass


@dataclass(frozen=True, slots=True)
class WithholdingRate:
    section: str
    category: str
    description: str
    effective_from: date
    effective_to: date | None
    company_active: Decimal
    company_inactive: Decimal
    other_active: Decimal
    other_inactive: Decimal
    annual_threshold: Decimal

    def rate_for(self, *, is_company: bool, on_active_list: bool) -> Decimal:
        if is_company:
            return self.company_active if on_active_list else self.company_inactive
        return self.other_active if on_active_list else self.other_inactive

    def covers(self, when: date) -> bool:
        if when < self.effective_from:
            return False
        return self.effective_to is None or when <= self.effective_to


@dataclass(frozen=True, slots=True)
class SalesTaxRate:
    code: str
    description: str
    effective_from: date
    effective_to: date | None
    rate: Decimal
    claimable: bool = True

    def covers(self, when: date) -> bool:
        if when < self.effective_from:
            return False
        return self.effective_to is None or when <= self.effective_to


@dataclass(slots=True)
class RateTable:
    jurisdiction: str
    authority: str
    version: str
    withholding: list[WithholdingRate]
    sales_tax: list[SalesTaxRate]
    further_tax_rate: Decimal
    input_tax_limit: Decimal

    def withholding_for(self, category: str, when: date) -> WithholdingRate:
        found = [
            rate
            for rate in self.withholding
            if rate.category == category and rate.covers(when)
        ]
        if not found:
            known = sorted({rate.category for rate in self.withholding})
            raise RateNotFound(
                f"no withholding rate for {category!r} on {when}; known categories: {known}"
            )
        # The most recently enacted rate that was in force on the date.
        return max(found, key=lambda rate: rate.effective_from)

    def sales_tax_for(self, code: str, when: date) -> SalesTaxRate:
        found = [rate for rate in self.sales_tax if rate.code == code and rate.covers(when)]
        if not found:
            known = sorted({rate.code for rate in self.sales_tax})
            raise RateNotFound(f"no sales tax rate {code!r} on {when}; known codes: {known}")
        return max(found, key=lambda rate: rate.effective_from)

    @property
    def categories(self) -> list[str]:
        return sorted({rate.category for rate in self.withholding})


@functools.lru_cache(maxsize=4)
def load(jurisdiction: str = DEFAULT_JURISDICTION) -> RateTable:
    path = RATES_DIR / f"{jurisdiction}.yaml"
    if not path.exists():
        available = ", ".join(sorted(p.stem for p in RATES_DIR.glob("*.yaml")))
        raise FileNotFoundError(f"no rate table {jurisdiction!r}; available: {available}")

    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return RateTable(
        jurisdiction=raw["jurisdiction"],
        authority=raw.get("authority", ""),
        version=str(raw.get("version", "")),
        withholding=[_withholding(entry) for entry in raw.get("withholding", [])],
        sales_tax=[_sales_tax(entry) for entry in raw.get("sales_tax", [])],
        further_tax_rate=_decimal(raw.get("further_tax", [{}])[0].get("rate", "0")),
        input_tax_limit=_decimal(
            raw.get("input_tax_limit", [{}])[0].get("percentage_of_output", "100")
        ),
    )


def _withholding(entry: dict) -> WithholdingRate:
    rates = entry["rates"]
    return WithholdingRate(
        section=entry["section"],
        category=entry["category"],
        description=entry.get("description", ""),
        effective_from=_date(entry["effective_from"]),
        effective_to=_date(entry["effective_to"]) if entry.get("effective_to") else None,
        company_active=_decimal(rates["company"]["active"]),
        company_inactive=_decimal(rates["company"]["inactive"]),
        other_active=_decimal(rates["other"]["active"]),
        other_inactive=_decimal(rates["other"]["inactive"]),
        annual_threshold=_decimal(entry.get("annual_threshold", "0")),
    )


def _sales_tax(entry: dict) -> SalesTaxRate:
    return SalesTaxRate(
        code=entry["code"],
        description=entry.get("description", ""),
        effective_from=_date(entry["effective_from"]),
        effective_to=_date(entry["effective_to"]) if entry.get("effective_to") else None,
        rate=_decimal(entry["rate"]),
        claimable=bool(entry.get("claimable", True)),
    )


def _decimal(value) -> Decimal:
    return Decimal(str(value))


def _date(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value))
