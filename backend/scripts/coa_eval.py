"""How good is the chart-of-accounts matcher, and at what?

Written because the project had no answer to that question. There are nine
hand-written cases in ``tests/test_coa.py``; those are a smoke test that the
wiring works, not a measurement, and no accuracy figure quoted without a
labelled set means anything.

Three things this is careful about, because each of them is a way to produce a
number that is wrong in a direction that flatters the project.

**Plain accuracy is the wrong headline.** The normaliser abstains below
``ACCEPT_THRESHOLD`` and leaves the account unmapped for a human to place. An
abstention costs an auditor thirty seconds. A confident wrong answer costs them
a misstatement they had no reason to look for. So the outcomes are counted in
three buckets -- right, abstained, *confidently wrong* -- and the last is the
one to minimise. A matcher that scores 62% right / 38% wrong is far worse than
one scoring 62% right / 33% abstained / 5% wrong, and plain accuracy calls them
identical.

**Top-1 is the wrong granularity.** The inspector offers the auditor the ranked
candidates and they pick. Top-3 recall is what the product actually needs.

**Synthesising probes from the taxonomy measures memorisation.** The matcher
indexes exactly the names and keywords this file would perturb, so any figure
from ``--source taxonomy`` is an upper bound on robustness to surface variation
and says nothing about generalising to vocabulary nobody has seen. It is
reported separately and labelled as such. Real client wordings live in
``held_out.csv`` and are the only figure worth quoting in a report.

    python scripts/coa_eval.py
    python scripts/coa_eval.py --source held-out --csv data/eval/held_out.csv
"""

from __future__ import annotations

import argparse
import csv
import random
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from ledgeriq.coa import load
from ledgeriq.coa.matcher import build_matcher
from ledgeriq.coa.normalizer import ACCEPT_THRESHOLD

# The transformations a real Pakistani SME chart applies to a statutory
# caption. Each is drawn from wordings that actually appear in practice rather
# than invented, which is what keeps this from being a test of nothing.
ABBREVIATIONS = {
    "accumulated": "accum.",
    "depreciation": "depn",
    "receivable": "recble",
    "furniture": "furn.",
    "fixtures": "fixt.",
    "property": "prop.",
    "equipment": "eqpt",
    "administrative": "admin",
    "expenses": "exp.",
    "account": "a/c",
    "and": "&",
    "payable": "pybl",
}

# Branch, location and ledger suffixes. Real charts almost never carry the bare
# caption; they carry the caption plus where it sits in the business.
SUFFIXES = [
    "- Head Office",
    "- Lahore",
    "- Karachi",
    "- Local",
    "- Import",
    "- Branch 2",
    "(Current)",
    "- Main",
]


@dataclass
class Probe:
    text: str
    expected: str


@dataclass
class Outcome:
    right: int = 0
    abstained: int = 0
    wrong: int = 0
    in_top3: int = 0
    total: int = 0

    def add(self, correct: bool, confident: bool, top3: bool) -> None:
        self.total += 1
        if top3:
            self.in_top3 += 1
        if not confident:
            self.abstained += 1
        elif correct:
            self.right += 1
        else:
            self.wrong += 1

    def report(self, label: str) -> None:
        if not self.total:
            print(f"{label}: nothing to score")
            return
        pct = lambda n: f"{100 * n / self.total:5.1f}%"  # noqa: E731
        print(f"\n{label}  (n = {self.total})")
        print(f"  right, confidently      {pct(self.right)}   {self.right}")
        print(f"  abstained (unmapped)    {pct(self.abstained)}   {self.abstained}")
        print(f"  WRONG, confidently      {pct(self.wrong)}   {self.wrong}   <- the costly bucket")
        print(f"  correct line in top 3   {pct(self.in_top3)}   {self.in_top3}")
        if self.right + self.wrong:
            precision = self.right / (self.right + self.wrong)
            print(f"  precision when it commits {100 * precision:5.1f}%")
        print(f"  coverage (it committed)   {100 * (self.right + self.wrong) / self.total:5.1f}%")


def perturb(name: str, rng: random.Random) -> str:
    """One plausible client wording of a statutory caption."""
    text = name.lower()

    # Charts rarely spell out a full statutory caption; they keep the head of
    # it. "Issued, subscribed and paid up share capital" becomes "Share
    # capital", which is the single hardest thing about this problem.
    text = re.sub(r"[,()]", " ", text)
    words = text.split()
    if len(words) > 3 and rng.random() < 0.6:
        keep = rng.randint(2, min(4, len(words)))
        start = rng.randint(0, len(words) - keep)
        words = words[start : start + keep]

    if rng.random() < 0.7:
        words = [ABBREVIATIONS.get(w, w) for w in words]

    text = " ".join(words).title()
    if rng.random() < 0.55:
        text = f"{text} {rng.choice(SUFFIXES)}"
    return text.strip()


def from_taxonomy(taxonomy, per_line: int, seed: int) -> list[Probe]:
    rng = random.Random(seed)
    probes: list[Probe] = []
    for line in taxonomy:
        if getattr(line, "is_subtotal", False):
            continue
        for _ in range(per_line):
            probes.append(Probe(perturb(line.name, rng), line.code))
    return probes


def from_csv(path: Path) -> list[Probe]:
    """A hand-labelled set: two columns, ``account_name`` and ``line_code``."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    missing = {"account_name", "line_code"} - set(rows[0] if rows else {})
    if missing:
        raise SystemExit(f"{path} is missing column(s): {', '.join(sorted(missing))}")
    return [
        Probe(r["account_name"].strip(), (r.get("line_code") or "").strip())
        for r in rows
        if r["account_name"].strip()
    ]


def score(
    matcher, probes: list[Probe], show: int, threshold: float | None = None
) -> tuple[Outcome, Outcome]:
    """Positives and negatives are scored apart; blending them hides both."""
    cut = threshold or getattr(matcher, "accept_threshold", ACCEPT_THRESHOLD)
    positives, negatives = Outcome(), Outcome()
    misses: list[tuple[str, str, str, float]] = []
    abstentions: list[str] = []

    for probe in probes:
        ranked = matcher.rank(probe.text, top_k=3)
        top = ranked[0] if ranked else None
        confident = bool(top and top.score >= cut)

        if not probe.expected:
            # Correct behaviour is to stay quiet. Committing to any line at all
            # is the failure, whichever line it happens to pick.
            # Inverted deliberately. `Outcome.add` files anything unconfident
            # under "abstained", which is the right bucket for a positive and
            # the wrong one here: for an account that should never be
            # classified, abstaining IS the correct answer, so it is recorded
            # as one. Passing it through unchanged reported 0 right and 0
            # wrong out of 4, which is how this bug announced itself.
            negatives.add(correct=not confident, confident=True, top3=not confident)
            if confident and top:
                misses.append((probe.text, "(abstain)", top.line.code, top.score))
            continue

        correct = bool(top and top.line.code == probe.expected)
        positives.add(correct, confident, any(c.line.code == probe.expected for c in ranked))
        if confident and not correct:
            misses.append((probe.text, probe.expected, top.line.code, top.score))
        elif not confident:
            best = f", best {top.line.code} @ {top.score:.2f}" if top else ""
            abstentions.append(f"{probe.text[:40]:42} wanted {probe.expected}{best}")

    if misses and show:
        print()
        print(f"  Confidently wrong, worst first ({len(misses)} total, showing {min(show, len(misses))}):")
        for text, expected, got, sc in sorted(misses, key=lambda m: -m[3])[:show]:
            print(f"    {text[:40]:42} want {expected:26} got {got:26} @ {sc:.2f}")

    if abstentions and show:
        print()
        print(f"  Abstained ({len(abstentions)} total, showing {min(show, len(abstentions))}):")
        for entry in abstentions[:show]:
            print(f"    {entry}")

    return positives, negatives


def sweep(matcher, probes: list[Probe]) -> int:
    """The precision/coverage curve, so the threshold is chosen, not assumed.

    The hard-coded 0.62 was fitted by eye against the lexical score
    distribution. The hybrid blends 40% of a cosine similarity, which for short
    phrases lives in a quite different range, so the same cut-off means
    something else entirely on the combined score. This prints the trade so a
    number can be picked against a stated precision target rather than a guess.
    """
    # Ranked once; the threshold only decides what to do with the ranking, so
    # re-running the matcher per candidate threshold would measure nothing new.
    ranked = [(p, matcher.rank(p.text, top_k=1)) for p in probes]

    print()
    print("  cut   commit   right   wrong   precision   coverage")
    print("  " + "-" * 52)
    best = None
    for cut in [x / 100 for x in range(30, 91, 2)]:
        right = wrong = committed = positives = 0
        for probe, candidates in ranked:
            top = candidates[0] if candidates else None
            confident = bool(top and top.score >= cut)
            if probe.expected:
                positives += 1
                if confident:
                    committed += 1
                    if top.line.code == probe.expected:
                        right += 1
                    else:
                        wrong += 1
            elif confident:
                # A negative it committed to is a wrong commitment.
                committed += 1
                wrong += 1
        if not committed:
            continue
        precision = right / committed
        coverage = committed / max(positives, 1)
        flag = ""
        # The best cut is the one giving the widest coverage at >= 95% precision:
        # for this product, precision is the constraint and coverage the thing
        # being maximised under it, never the other way round.
        if precision >= 0.95 and (best is None or coverage > best[2]):
            best = (cut, precision, coverage)
            flag = "  <-"
        print(
            f"  {cut:.2f}  {committed:5d}   {right:5d}   {wrong:5d}"
            f"     {100 * precision:5.1f}%     {100 * coverage:5.1f}%{flag}"
        )

    if best:
        print()
        print(f"  Widest coverage at >= 95% precision: threshold {best[0]:.2f} "
              f"-> {100 * best[1]:.1f}% precision, {100 * best[2]:.1f}% coverage")
    else:
        print()
        print("  No threshold reaches 95% precision on this set.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--taxonomy", default="fifth_schedule")
    parser.add_argument("--source", choices=("taxonomy", "held-out"), default="taxonomy")
    parser.add_argument("--csv", type=Path, help="labelled set for --source held-out")
    parser.add_argument("--per-line", type=int, default=6)
    parser.add_argument("--seed", type=int, default=20250906)
    parser.add_argument("--show", type=int, default=12, help="how many failures to print")
    parser.add_argument("--lexical-only", action="store_true")
    parser.add_argument(
        "--sweep",
        action="store_true",
        help="try every threshold and report the precision/coverage curve",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        help="override ACCEPT_THRESHOLD for this run",
    )
    args = parser.parse_args()

    taxonomy = load(args.taxonomy)
    matcher = build_matcher(taxonomy, semantic=not args.lexical_only)

    print(f"taxonomy      {args.taxonomy}  ({len(list(taxonomy))} reporting lines)")
    print(f"matcher       {matcher.method}")
    print(f"threshold     {args.threshold or getattr(matcher, 'accept_threshold', ACCEPT_THRESHOLD)}"
          "  (below this the account is left unmapped)")

    if args.source == "held-out":
        if not args.csv:
            raise SystemExit("--source held-out needs --csv pointing at a labelled file")
        probes = from_csv(args.csv)
        label = f"HELD-OUT, hand-labelled  [{args.csv.name}]"
    else:
        probes = from_taxonomy(taxonomy, args.per_line, args.seed)
        label = "SYNTHETIC from the taxonomy  [upper bound -- see the module docstring]"

    if args.sweep:
        return sweep(matcher, probes)

    positives, negatives = score(matcher, probes, args.show, args.threshold)
    positives.report(label)
    if negatives.total:
        print()
        print(f"NEGATIVES -- should NOT be classified at all  (n = {negatives.total})")
        print(f"  correctly left alone    {100 * negatives.right / negatives.total:5.1f}%   {negatives.right}")
        print(f"  WRONGLY classified      {100 * negatives.wrong / negatives.total:5.1f}%   {negatives.wrong}")

    if args.source == "taxonomy":
        print(
            "\n  These probes are perturbations of the very strings the matcher indexes.\n"
            "  Read them as robustness to abbreviation and truncation, never as accuracy\n"
            "  on a chart nobody has seen. Quote the held-out figure in the report."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
