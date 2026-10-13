# Evaluation plan

The specification declares a research-derived track and claims extraction
precision above 99%, but defines no dataset, no ground truth process and no
metric. That gap is the single most likely thing to be challenged at a defence,
because a precision figure with no test set behind it cannot be checked.

This document is the missing half. It is written before the measurements so
that the thresholds are not chosen after seeing the results.

## What is being claimed

Three separate claims, each measured differently. Conflating them is how a
system ends up reporting "99% accurate" on a number nobody can interpret.

| Claim | Measured on | Metric |
|---|---|---|
| The extractor reads the document correctly | cell values against a hand-keyed gold file | cell-level precision, recall, F1 |
| The table structure survives | reconstructed grid against gold grid | TEDS, plus a page-continuation accuracy |
| The system does not issue wrong statements | packs compiled from corrupted inputs | escalation rate, false-acceptance rate |

The third matters most and is the one an auditor would ask about. A system that
reads 99% of cells correctly and silently issues a balance sheet built on the
other 1% is worse than one that reads 95% and refuses.

## Dataset

**Target: 120 documents.** Below about eighty the confidence intervals on a
per-cell F1 are wide enough that a two-point difference between configurations
means nothing.

| Stratum | Count | Why it is in the set |
|---|---|---|
| Clean exports (xlsx, csv) | 25 | The easy majority; establishes the ceiling |
| Born-digital PDFs | 30 | Text layer present, no model needed |
| Clean scans, 300 DPI | 25 | The model's best case |
| Poor scans and photographs, 150–200 DPI | 25 | Skew, shadow, phone capture |
| Multi-page continued tables | 15 | The failure the project is built against |

Sourced from: publicly filed accounts of non-listed companies, the sample trial
balances published with accounting textbooks, and synthetic ledgers generated
from the schema with realistic account naming. Client documents are not used;
if a practising accountant supplies real ones for the acceptance test, the
figures are redacted and the file never enters the repository.

**Deliberately included:** documents with accounting dashes for nil, parenthetical
negatives, credit balances on asset accounts, subtotal rows, footers, and at
least ten with a genuine arithmetic error already in the source. That last group
is the point: a document that does not balance because the *preparer* was wrong
must not be "repaired" into agreement.

## Ground truth

For each document, a JSON file recording every cell: text as printed, parsed
value, row, column, page, and bounding box. Produced by one person and checked
by a second, with disagreements resolved by looking at the document rather than
by discussion. Inter-annotator agreement on the parsed value is reported; below
0.98 the labelling instructions are wrong and get rewritten before any model is
measured.

Gold files live under `backend/tests/data/gold/` and are version controlled.
The documents themselves are not, where licensing does not permit it; a
manifest with checksums stands in.

## Metrics

**Cell level.** A cell is correct when the parsed `Decimal` equals gold exactly.
Not "within a tolerance" — an amount is right or it is not.

- Precision: correct cells / cells extracted
- Recall: correct cells / cells in gold
- F1, reported separately for numeric and textual cells, because they fail
  differently and averaging them hides which

**Structure.** Tree-edit-distance similarity (TEDS) against the gold grid, plus
a continuation accuracy: of the 15 multi-page documents, in how many is the
table joined correctly and completely. This is a small denominator and is
reported as a count, not a percentage.

**System level.** The one that decides whether the thing works.

- **Escalation rate** — proportion of documents with an injected or genuine
  error where the system refuses rather than proceeding
- **False acceptance rate** — proportion where it compiles a pack that balances
  but contains a wrong figure. **This is the number to minimise, and a false
  acceptance is roughly a hundred times worse than a false escalation.**
- **Localisation hit rate** — where the system escalates, how often the true
  cell is in the candidate set, and its rank within it
- **Ambiguity size** — median number of surviving candidates. The measure of
  whether the extra invariants are earning their place

**Performance**, on the target hardware (RTX 3050 laptop, 4 GB, ~2.8 GB free
with the desktop shell running): pages per minute, peak VRAM, and solver wall
time at the 95th percentile. Reported per stratum; an average over clean
spreadsheets and 300 DPI scans is meaningless.

## Error injection

Real documents with real errors are scarce, so the system-level metrics are
driven by controlled corruption of documents already known to be correct. Each
gold document is corrupted one hundred times, once per run, with a defect drawn
from the distribution below — chosen to match how OCR actually fails rather
than uniformly at random.

| Defect | Weight | Detectable by |
|---|---|---|
| Single digit substituted | 40% | parity |
| Two digits transposed | 15% | parity |
| Digit dropped or inserted | 15% | parity |
| Decimal point moved | 10% | parity |
| Sign or bracket lost | 10% | parity |
| Whole row dropped | 5% | parity, and no repair exists |
| Two errors that cancel | 5% | **nothing** — reported as a known blind spot |

That last row is not a defect in the implementation, it is a property of the
method: two compensating errors leave every linear invariant satisfied. It is
reported rather than hidden, and it is the honest answer to "can this system
guarantee correctness".

## Comparison

Against the alternatives the specification criticises, on the same documents:

1. A commercial extractor (whichever has a usable free tier at the time)
2. A frontier language model, prompted to return the table as JSON
3. This system with the symbolic layer disabled — the ablation that shows what
   the solver actually contributes

Comparison 3 is the important one and the only one that is fully controlled.
The others depend on services whose behaviour changes between the measurement
and the defence, so the date and version of each is recorded.

## Acceptance thresholds

Set now, before measurement:

- Cell F1 on born-digital and spreadsheet input: **≥ 0.995**. These are not
  predictions; anything below this is a parser bug.
- Cell F1 on 300 DPI scans: **≥ 0.97**
- Cell F1 on poor scans: **≥ 0.90**, and where it is not met the system must
  escalate rather than proceed
- False acceptance rate across all strata: **≤ 0.5%**
- Escalation rate on injected single-cell errors: **≥ 99%**
- Localisation hit rate: **≥ 95%** with median ambiguity ≤ 3

The headline claim that survives measurement is not "99% accurate". It is
closer to: *no arithmetically inconsistent statement pack is issued, and where
the input cannot be read with confidence the system says which figure it
doubts.* That claim is defensible, testable, and more useful to an auditor than
a precision percentage.

---

# Measured results — chart of accounts classification

Everything below was produced by `backend/scripts/coa_eval.py` against two
hand-labelled sets in `backend/data/eval/`. Reproduce with the commands at the
end. All figures are on the **held-out test split**, which the taxonomy was
never tuned against.

## The two splits, and why there are two

| Split | n | Role |
|---|---|---|
| `dev.csv` | 65 | Tuning. Its errors were read, and the taxonomy vocabulary was expanded from them. **Burned as a test set** — any figure from it is optimistic. |
| `test.csv` | 78 positives + 4 negatives | Measurement. Written before any tuning; read only to produce the numbers below. |

The 4 negatives are accounts that *should not be classified at all* — a
suspense account, a party name used as a ledger head. Without them the only
bucket that costs anything cannot be measured.

## A leak, found and removed

The first version of these results claimed **87.2%** top-1. It was wrong.

93 keywords had been added to the taxonomy after reading the dev split's
failures. Auditing them against both corpora showed **49 of the 93 matched only
the test set** — the same domain knowledge that wrote the test set had leaked
back into the classifier's vocabulary. Exactly the trap this document warns
about, committed while writing the fix for it.

Those 49 were removed. The taxonomy now carries 239 keywords (from 195), every
one of them earned from the dev split or matching neither set. The numbers
below are from the corrected build; the 87.2% figure should not be quoted
anywhere.

## Results

Held-out test split, n = 78 classifiable + 4 negatives.

| | Baseline | Vocabulary | **Shipped** |
|---|---|---|---|
| Matcher | lexical | lexical | **hybrid** |
| Taxonomy keywords | 195 | 239 | **239** |
| Accept threshold | 0.62 | 0.62 | **0.55** |
| Right, confidently | 41.0% | 47.4% | **47.4%** |
| Abstained | 55.1% | 48.7% | **48.7%** |
| **Confidently wrong** | **3.8%** (3) | **3.8%** (3) | **3.8%** (3) |
| **Correct line in top 3** | 85.9% | 85.9% | **91.0%** |
| Precision when it commits | 91.4% | 92.5% | **92.5%** |
| Coverage | 44.9% | 51.3% | **51.3%** |
| Negatives correctly refused | 4 / 4 | 4 / 4 | **4 / 4** |

Two separate gains, from two different changes:

- **Vocabulary (+6.4 points top-1, +6.4 coverage).** Cheap, needs no ML, and
  the largest single lever available. Ranking was unaffected — top-3 did not
  move — because the keywords lifted scores past the threshold rather than
  reordering candidates.
- **Semantic matching (+5.1 points top-3).** The `all-MiniLM-L6-v2` half had
  never run: `sentence-transformers` is an optional extra and was absent, so
  `build_matcher` silently fell back to lexical-only. Installed and measured
  for the first time here. Its entire contribution is to **ranking** — top-1 is
  unchanged, top-3 goes 85.9% → 91.0%. For a tool that shows an auditor the
  ranked candidates, that is where the value is.

## Why 47.4% is the wrong headline

The system abstains rather than guessing. Three outcomes, and they do not cost
the same: an abstention costs an auditor thirty seconds; a confident
misclassification puts a misstatement in a signed statutory pack.

The defensible statement is: **when it commits, it is right 92.5% of the time;
the correct statutory line is among the three it offers 91.0% of the time; and
it refused every account that should not have been classified.**

## A threshold that was tried and rejected

The dev sweep suggested dropping the hybrid threshold from 0.55 to 0.46, and
predicted 96.8% precision there. On the test split it delivered **90.9%**,
taking confident errors from 3 to 5 to buy coverage (51.3% → 70.5%).

Rejected on the stated priority: precision is the constraint, coverage is what
is maximised under it. This is also a worked example of a dev split flattering
a decision, and of the fix being to measure rather than to argue.

Honest caveat: choosing between the two settings used a test reading. With only
78 labelled accounts there is no third split to spend; the remedy is more
labelled data, not more cleverness.

## What did not move, and why

**Confident errors stayed at 3.** All three are the failure mode identified in
`docs/competitors.md` §3.2 — the account name denotes the wrong entity:

| Account | Correct | Predicted |
|---|---|---|
| Purchases Of Raw Material | Cost of sales | Stock in trade |
| Finance Cost Payable | Accrued mark-up | Finance cost |
| Bank Interest On Term Loan | Finance cost | Short term borrowings |

No amount of string or embedding similarity fixes these: the name genuinely is
more similar to the wrong answer. They need a signal outside the text — the
balance sign, the account-code block, or what the sibling accounts did. That is
the next lever, and it needs no machine learning.

## Reproducing

```bash
cd backend
python scripts/coa_eval.py --source held-out --csv data/eval/test.csv   # shipped config
python scripts/coa_eval.py --source held-out --csv data/eval/test.csv --lexical-only
python scripts/coa_eval.py --source held-out --csv data/eval/dev.csv --sweep
```

`sentence-transformers` and a CPU build of `torch` must be installed for the
hybrid path; without them the matcher falls back to lexical-only and the
numbers are the middle column.
