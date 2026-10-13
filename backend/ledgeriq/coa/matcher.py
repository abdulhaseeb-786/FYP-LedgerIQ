"""Matching a client account name onto a statutory reporting line.

Two independent signals, because neither is sufficient on its own:

* Lexical. Strong on the abbreviations real charts are full of -- "A/C REC",
  "Accum. Depn", "Furn & Fixt" -- and it needs no model, so the whole pipeline
  stays testable on a machine with no GPU and nothing downloaded.
* Semantic (all-MiniLM-L6-v2 sentence embeddings). Strong where the wording
  shares no tokens with the statutory caption at all: "Amounts owed by
  customers" against "Trade debts".

The lexical scorer is not a plain fuzzy ratio. The obvious choice,
rapidfuzz's token_set_ratio, is actively wrong here: it ignores tokens the
query has and the candidate does not, so "A/C Receivable - Local" scores a
perfect match against the two-word keyword "tax receivable". Every short
keyword in the taxonomy becomes a magnet.

Instead each token is weighted by its inverse document frequency across the
taxonomy's own vocabulary, so "receivable" counts for far more than "account"
and an unrecognised word such as "Zibber" counts for most of all -- which is
what stops nonsense accounts from matching anything at 0.7 confidence. A
character-level ratio is blended in to absorb typos.
"""

from __future__ import annotations

import logging
import math
from collections import Counter
from dataclasses import dataclass
from typing import Protocol

from rapidfuzz import fuzz

from . import text as textutil
from .taxonomy import ReportingLine, Taxonomy

log = logging.getLogger(__name__)

EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

# Weight on the semantic score when both signals are available. Lexical carries
# more because statutory captions and client account names overlap heavily in
# vocabulary; semantic earns its keep on the minority that do not.
SEMANTIC_WEIGHT = 0.40

# Each matcher carries the confidence below which its own output should not be
# trusted, because the two produce scores on genuinely different scales and one
# constant cannot serve both.
#
# The lexical score is an IDF-weighted F1 blended with a character ratio, and
# lands high when the words genuinely overlap. The hybrid mixes in 40% of a
# MiniLM cosine, which for two-to-four word phrases sits in a much narrower band
# around the middle -- so the same numeric cut-off means something far stricter
# on the combined score, and the hybrid was silently abstaining on matches it
# had ranked correctly.
#
# Both are set above what unclassifiable text scores, which is the floor that
# actually constrains the choice. On this taxonomy "Suspense Account" -- the
# hardest of the nonsense heads, because both its words are real accounting
# vocabulary -- reaches 0.54 lexical and 0.38 hybrid. Each cut-off sits clear of
# its own floor, so a suspense account stays unmapped, which is the behaviour
# the whole abstention mechanism exists for.
#
# Chosen from the precision/coverage curve in `scripts/coa_eval.py --sweep`.
#
# 0.46 was tried and rejected. The development split predicted 96.8% precision
# there; the held-out split delivered 90.9%, taking the confident errors from 3
# to 5 to buy coverage. On a tool whose entire safety argument is that an
# abstention costs thirty seconds and a confident misclassification costs a
# misstatement in a signed pack, that is the wrong side of the trade. 0.55 is
# the conservative setting and stays there until a larger labelled set can
# justify moving it.
LEXICAL_ACCEPT = 0.62
HYBRID_ACCEPT = 0.55

# Within the lexical score, how much comes from weighted token overlap versus
# raw character similarity. Token overlap leads; the character ratio is there
# to survive typos and spelling variants, not to drive the decision.
CHARACTER_WEIGHT = 0.30


@dataclass(frozen=True, slots=True)
class Candidate:
    line: ReportingLine
    score: float
    method: str

    def __str__(self) -> str:
        return f"{self.line.code} ({self.score:.2f} via {self.method})"


class Matcher(Protocol):
    method: str
    accept_threshold: float

    def rank(self, text: str, top_k: int = 3) -> list[Candidate]: ...


class LexicalMatcher:
    """IDF-weighted token overlap against every surface form in the taxonomy."""

    method = "lexical"
    accept_threshold = LEXICAL_ACCEPT

    def __init__(self, taxonomy: Taxonomy):
        self.taxonomy = taxonomy
        # One entry per phrase rather than per line: a hit on a single keyword
        # should not be diluted by the forty other keywords on the same line.
        self._phrases: list[tuple[ReportingLine, tuple[str, ...]]] = []
        for line in taxonomy:
            for surface in (line.name, *line.keywords):
                tokens = tuple(textutil.tokenise(surface))
                if tokens:
                    self._phrases.append((line, tokens))

        self._idf = _build_idf(tokens for _, tokens in self._phrases)
        self._unknown_idf = max(self._idf.values(), default=1.0)

    def rank(self, text: str, top_k: int = 3) -> list[Candidate]:
        query = tuple(textutil.tokenise(text))
        if not query:
            return []

        query_weight = self._weight(query)
        flat_query = " ".join(query)

        best: dict[str, float] = {}
        for line, tokens in self._phrases:
            overlap = self._weight(set(query) & set(tokens))
            if not overlap:
                continue
            precision = overlap / query_weight
            recall = overlap / self._weight(tokens)
            f1 = 2 * precision * recall / (precision + recall)
            character = fuzz.token_sort_ratio(flat_query, " ".join(tokens)) / 100
            score = (1 - CHARACTER_WEIGHT) * f1 + CHARACTER_WEIGHT * character
            if score > best.get(line.code, 0.0):
                best[line.code] = score

        ordered = sorted(best.items(), key=lambda kv: kv[1], reverse=True)[:top_k]
        return [Candidate(self.taxonomy[code], score, self.method) for code, score in ordered]

    def _weight(self, tokens) -> float:
        return sum(self._idf.get(t, self._unknown_idf) for t in tokens)


class EmbeddingMatcher:
    """Cosine similarity over sentence-transformer embeddings.

    The model is loaded lazily and pinned to CPU by default: it is under 100 MB
    and the GPU budget belongs to the vision model in Module 7.
    """

    method = "semantic"
    accept_threshold = HYBRID_ACCEPT

    def __init__(self, taxonomy: Taxonomy, model_name: str = EMBEDDING_MODEL, device: str = "cpu"):
        from sentence_transformers import SentenceTransformer

        self.taxonomy = taxonomy
        self._model = SentenceTransformer(model_name, device=device)
        self._codes = [line.code for line in taxonomy]
        self._vectors = self._model.encode(
            [line.match_text for line in taxonomy],
            normalize_embeddings=True,
            show_progress_bar=False,
        )

    def rank(self, text: str, top_k: int = 3) -> list[Candidate]:
        query = self._model.encode([text], normalize_embeddings=True, show_progress_bar=False)
        scores = (self._vectors @ query[0]).tolist()
        ordered = sorted(zip(self._codes, scores), key=lambda kv: kv[1], reverse=True)[:top_k]
        return [
            Candidate(self.taxonomy[code], float(score), self.method)
            for code, score in ordered
        ]


class HybridMatcher:
    """Weighted combination of the lexical and semantic matchers."""

    method = "hybrid"
    accept_threshold = HYBRID_ACCEPT

    def __init__(self, lexical: LexicalMatcher, semantic: EmbeddingMatcher | None = None):
        self.lexical = lexical
        self.semantic = semantic
        self.taxonomy = lexical.taxonomy

    def rank(self, text: str, top_k: int = 3) -> list[Candidate]:
        if self.semantic is None:
            return self.lexical.rank(text, top_k)

        pool = max(top_k * 4, 12)
        combined: dict[str, float] = {}
        for candidate in self.lexical.rank(text, pool):
            combined[candidate.line.code] = (1 - SEMANTIC_WEIGHT) * candidate.score
        for candidate in self.semantic.rank(text, pool):
            combined[candidate.line.code] = (
                combined.get(candidate.line.code, 0.0) + SEMANTIC_WEIGHT * candidate.score
            )

        ordered = sorted(combined.items(), key=lambda kv: kv[1], reverse=True)[:top_k]
        return [Candidate(self.taxonomy[code], score, self.method) for code, score in ordered]


def build_matcher(taxonomy: Taxonomy, *, semantic: bool = True, device: str = "cpu") -> Matcher:
    """Best matcher the machine can actually support.

    Falls back to lexical-only rather than failing when torch or the model
    weights are absent, so a fresh checkout runs before anything is downloaded.
    """
    lexical = LexicalMatcher(taxonomy)
    if not semantic:
        return lexical
    try:
        return HybridMatcher(lexical, EmbeddingMatcher(taxonomy, device=device))
    except Exception as exc:  # noqa: BLE001 - import failure and download failure are the same to us
        log.warning("semantic matcher unavailable (%s); falling back to lexical only", exc)
        return lexical


def _build_idf(token_sets) -> dict[str, float]:
    """Smoothed IDF over the taxonomy's phrases, treating each phrase as a document."""
    counts: Counter[str] = Counter()
    total = 0
    for tokens in token_sets:
        total += 1
        counts.update(set(tokens))
    return {token: math.log((total + 1) / (n + 1)) + 1.0 for token, n in counts.items()}
