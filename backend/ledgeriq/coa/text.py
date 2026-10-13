"""Normalising account descriptions before they are matched.

Charts of accounts are written by people typing quickly into a box with a
character limit. "Accum. Depn - Furn & Fixt." has to reach the matcher looking
enough like "Accumulated depreciation, furniture and fixtures" to score, and no
amount of embedding cleverness compensates for not doing this first.
"""

from __future__ import annotations

import functools
import re

import yaml

from ..paths import bundled_data

LEXICON_PATH = bundled_data() / "taxonomy" / "abbreviations.yaml"

# Words that appear in nearly every account name and carry no signal. Kept
# short deliberately -- an aggressive stop list throws away "other", which is
# the entire difference between "Other income" and "Income".
_STOPWORDS = {"a", "an", "the", "of", "for", "to", "and", "in", "on", "at", "no", "nos"}

_EASTERN_DIGITS_TABLE = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_PUNCT = re.compile(r"[^0-9a-z\u0600-\u06FF]+", re.UNICODE)
# Trailing account numbers and branch codes: "MCB Current A/C 0123", "Cash 002".
_TRAILING_DIGITS = re.compile(r"\b\d{2,}\b")


@functools.lru_cache(maxsize=1)
def _lexicon() -> tuple[dict[str, str], list[tuple[str, str]]]:
    raw = yaml.safe_load(LEXICON_PATH.read_text(encoding="utf-8"))
    tokens = {k.lower(): v.lower() for k, v in (raw.get("tokens") or {}).items()}
    phrases = sorted(
        ((k.lower(), v.lower()) for k, v in (raw.get("phrases") or {}).items()),
        key=lambda kv: len(kv[0]),
        reverse=True,
    )
    return tokens, phrases


def tokenise(text: str) -> list[str]:
    """Lowercase, expand abbreviations, drop noise, singularise."""
    tokens, phrases = _lexicon()

    cleaned = text.translate(_EASTERN_DIGITS_TABLE).lower()
    flat = _PUNCT.sub(" ", cleaned)
    flat = _TRAILING_DIGITS.sub(" ", flat)
    flat = f" {' '.join(flat.split())} "

    for abbreviation, expansion in phrases:
        flat = flat.replace(f" {abbreviation} ", f" {expansion} ")

    out = []
    for token in flat.split():
        token = tokens.get(token, token)
        for part in token.split():
            if part in _STOPWORDS or part.isdigit():
                continue
            out.append(_singular(part))
    return out


def normalise(text: str) -> str:
    return " ".join(tokenise(text))


def _singular(word: str) -> str:
    """Crude but sufficient. The domain vocabulary is small and regular.

    Matters more than it looks: "trade receivables" and "receivable" must land
    on the same token or exact-match scoring silently degrades to fuzzy.
    """
    if not word.isascii():
        return word
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("ses", "xes", "ches", "shes")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word
