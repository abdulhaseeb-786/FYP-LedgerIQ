# Where the build differs from the specification, and why

Every deviation below was a deliberate choice with a reason. They are recorded
here so the reasons are available at a defence rather than reconstructed from
memory, and because "we considered X and rejected it because Y" is a stronger
answer than "we did what the document said".

---

## 1. PostgreSQL, Celery and Redis were dropped

**Specified:** FastAPI + Celery + Redis + PostgreSQL.
**Built:** FastAPI + SQLAlchemy + SQLite, work done in the request.

A task queue solves the problem of work outliving a request across a fleet of
workers. There is one user, one machine, and one process. Celery and Redis would
have added two services competing for memory on a laptop whose binding
constraint is already 4 GB of VRAM, in exchange for nothing.

SQLite is reached only through SQLAlchemy, so PostgreSQL is a connection string
if a firm ever wants a shared engagement database. That is the whole migration.

**Answer to "isn't SQLite a toy?":** it is the most widely deployed database
in the world and it is the correct one for a single-writer desktop application.
The interesting engineering here is in the solvers, not in the storage.

## 2. The optimiser was moved to where an optimiser is actually needed

**Specified:** linear programming enforces `Σ debits − Σ credits = 0`.

Verifying that a column sums to zero is one line of arithmetic. Wrapping it in
PuLP does not make it linear programming, and an examiner who has taught
optimisation will say so.

The genuine combinatorial problem is one layer up: given a set of violated
invariants, find the **minimum-cardinality set of cells** whose correction
satisfies all of them simultaneously. That is a mixed-integer program with
big-M indicator constraints, it has real alternative optima that have to be
enumerated with no-good cuts, and it is what drives the re-scan loop.
`ledgeriq/verify/localize.py`.

The reconciliation engines are the second real use: one-to-many matching under
amount and date constraints is set packing, not assignment, so a polynomial
algorithm is not sufficient. `ledgeriq/recon/core.py`.

## 3. Modules 4 and 6 share one engine

Bank reconciliation and three-way invoice matching are the same problem with
different cost functions. They are built as one set-packing solver with two
scoring functions rather than two engines.

This is worth saying out loud rather than hiding: presenting them as separate
work invites the question "so is that one module counted twice?". Presenting
them as one abstraction with two instantiations is the better answer.

## 4. Rates and taxonomies are data, not code

Withholding rates change with every Finance Act. A rate compiled into a release
is wrong by the following July, and a prior-period recomputation needs the rate
that applied *then*, not the rate that applies now.

Both the statutory reporting taxonomy and the tax tables are effective-dated
YAML under `backend/data/`. The engine resolves by transaction date and raises
rather than guessing when no rate covers a date. Adding the Fourth Schedule for
listed companies is a new file.

## 5. Decimal everywhere; floats are rejected at the boundary

Not in the specification at all, and it would have quietly destroyed the central
claim. `0.1 + 0.2 != 0.3` in binary floating point, so a parity check on clean
data fails intermittently and the time goes on debugging the OCR.

`money()` raises `TypeError` on a float. Amounts cross the HTTP boundary as
strings because JSON numbers are doubles. The MILP works in integer paisa
because CBC is a floating point solver.

## 6. The localiser reports ambiguity instead of an answer

The specification describes identifying "the exact row or cell causing the
imbalance". With a single failing constraint over *n* cells there are *n*
equally optimal one-cell explanations, and no amount of solver work changes
that. Presenting one of them as *the* error would be a guess wearing a proof's
clothes, and a reviewer shown a single confident answer will accept it.

So every surviving diagnosis is returned, ranked by how much the correction
resembles a scanning error, and the interface says how many candidates there
are. Ambiguity shrinks as independent evidence is added, which is *why* the
extractor keeps printed subtotals and page carry-forwards rather than
discarding them as noise.

Demonstrable: parity alone gives four candidates with the true one ranked
second; one correctly-read printed subtotal reduces that to two with the true
one first at 0.95 plausibility.

## 7. The privacy argument was corrected

**Specified:** SOX and GDPR.

SOX is internal control over financial reporting, not a privacy statute, and
GDPR is European. Neither is the reason a Karachi audit firm cannot upload a
client ledger. The reasons that actually apply are the confidentiality clause in
the engagement letter, ICAP's ethical requirements on client information, and
Pakistan's data protection legislation. Citing the wrong statutes in a report
that is otherwise carefully jurisdiction-specific is an easy hit to take.

## 8. Vision checkpoints are configuration

The named models — "MonkeyOCRv2 0.7B", "OvisOCR2 0.8B" — could not be verified
as existing at those exact names and parameter counts. Small OCR-specialised
vision models are published and withdrawn faster than an academic year.

The vision backend therefore takes a checkpoint from `LEDGERIQ_VISION_MODEL`,
parses either grounded JSON or plain text, and degrades explicitly when the
model cannot produce bounding boxes — recording that the figures are
unlocatable rather than inventing coordinates. A missing checkpoint is a
configuration change, not a rewrite.

The backend selection order also matters: a PDF with a text layer is read from
the text layer, because running a vision model over characters that are
provably present is slower and strictly less accurate. The GPU is spent on the
pages that need it.

## 9. Multi-page stitching was specified as a complaint, not an algorithm

The specification attacks commercial tools for fragmenting continued tables
without saying how this system avoids it. `ledgeriq/ingest/tables.py` implements
it: column separators found by a coverage profile must align within a tolerance
proportional to page width, and the continuation page must either repeat the
header verbatim or have none. A *different* header starts a new table however
similar the geometry.

Coverage profiling rather than left-edge clustering matters because amount
columns are right-aligned, so their left edges are ragged and clustering on
them fails on exactly the columns that carry the money.

## 10. Benford's Law is guarded

Two ways to get this wrong, both handled. Below ~300 records the first-digit
distribution is noise and the test refuses rather than producing a
convincing-looking chart. Above a few tens of thousands, chi-square rejects
conformity for deviations too small to investigate, so Nigrini's mean absolute
deviation is the trigger and chi-square is reported alongside it.

## 11. Note-to-face reconciliation was added

Not specified, and found by a failing test: the fixed asset note disagreed with
the balance sheet because an asset sat in the register but had never been
capitalised in the ledger. Trusting either source silently would have produced
a statement pack that balanced perfectly and was wrong. Any note whose total
differs from the line it explains now blocks the pack from being issued.

## 12. The transaction boundary is the operation, not the request

FastAPI tears dependencies down *after* the response is sent, so committing in
the session dependency acknowledges a write to the client before it is durable.
Observed directly: a `POST /engagements` returned 201 and the immediately
following request 404'd on the engagement it had just created. Commits moved
into the service layer, with a regression test.

## 13. Scope actually cut

Stated plainly rather than left to be discovered:

- **Fourth Schedule** (listed companies) is not implemented. The Fifth Schedule
  is. Recommendation: keep it that way for FYP-1 and add the Fourth in FYP-2 —
  it is the single heaviest domain lift in the specification and it is
  currently scheduled into the first semester alongside two other core modules.
- **Cash flow statement** is not compiled. The indirect method needs a prior
  period comparative, which the ingestion path does not yet supply. Producing
  one from a single period would mean inventing the movements.
- **ag-Grid** was not used. The grid is a plain table; the data is hundreds of
  rows, not hundreds of thousands, and the enterprise features that justify the
  dependency are not needed.

## 14. Production decisions

These came after the first build, when the target changed from a capstone to
something a firm would pay for.

**Authentication is scrypt from the standard library, not argon2.** The better
algorithm needs a compiled dependency, and this ships as a desktop installer to
firms whose finance machine has no toolchain and often no internet. The scheme
prefix in stored hashes makes a later migration transparent.

**Sessions are opaque tokens, not JWTs.** Revocation is a requirement here --
staff leave, laptops are lost, a password change must end every other session
-- and a JWT cannot be revoked without the revocation list it was meant to
avoid.

**Migrations are hand-rolled over SQLite's `user_version`, not Alembic.** One
file, one writer, no DBA, and a mandatory backup before any migration runs.
Alembic's machinery buys nothing at this scale and adds a dependency to the
installer.

**Licensing is offline Ed25519.** A licence that phones home would contradict
the product's whole argument. It is stated plainly in `licensing.py` that this
stops forgery and editing but not patching, because pretending otherwise leads
to worse decisions later.

**The permission model has two role systems.** An installation role and an
engagement role, and an administrator is deliberately *not* given access to
every engagement. Firms have conflict-of-interest walls; a model that ignores
them gets worked around in a week.

**Review modules stay available on a finalised engagement.** They read and
report rather than post. Blocking them would mean reopening a signed file in
order to look at it.

## 15. Bugs the production pass found

Recorded because each one was invisible until something specific was tried,
and each is a class of mistake rather than a one-off.

| Found by | Bug |
|---|---|
| A Windows upload | `mkstemp` leaves an open descriptor, so the temporary file could never be deleted -- a leak on every single upload |
| A dataset with a "Voucher" column | Greedy header matching let the *date* field claim it, because "voucher" is a substring of the synonym "voucher date"; the reference column then reported as unmapped several columns away from the real mistake |
| A 120-row general ledger | Spreadsheets were being split into synthetic pages and then failing to stitch back together, because column geometry is derived from the text present and differs page to page |
| A CSV exported without thousands separators | Amount columns were read as account codes, because `123456.00` matches every naive code pattern; the trial balance came back empty with no indication why |
| A benchmark at 500 rows | Duplicate account codes crashed the invariant model. Real sub-ledger exports contain them. Cells are now keyed by row position |
| A benchmark at 10,000 rows | Error localisation built a mixed-integer model with 30,000 variables and never returned. One failing constraint has a closed form; the solver is now reserved for the case that needs it |
| A benchmark at 1,000 bank entries | Subset-sum enumerated every combination of every size -- C(1000,4) -- and appeared to hang. Replaced with a pruned depth-first walk under a node budget |
| The packaged build | Reference data was located relative to `__file__`, which finds nothing when frozen; storage defaulted inside the temporary extraction directory that is deleted on exit |
| The packaged build | `doctor` imported modules by name for its check, which the bundler cannot see, so it reported the taxonomy as missing while the application used it perfectly well |
| The packaged build | The CBC solver binary ships inside PuLP's package and was not collected, so reconciliation failed at the moment the solver was invoked |
| Frontend rendering tests | Two unkeyed Fragments in mapped table rows, and two buttons both labelled "Reopen" visible at once |
| The clock passing local midnight | Licence expiry was evaluated in UTC against dates written as plain calendar days, so east of UTC every licence ran a few hours past its last day and the behaviour could not be tested between midnight and 5am |
| Timing the modules over HTTP | Bank reconciliation of a year's activity took twenty seconds. Three causes, all at least quadratic: every pair of entries was scored so that almost all could be rejected on an amount a sorted list answers by binary search; the group search's node budget bounded each target rather than the run, so nineteen hundred targets meant a thirty-eight million node ceiling; and a branch was bounded by the whole remaining tail, which on nine hundred entries always reaches, so that prune never once fired. Now 0.6 s |

## 16. What the reconciliation search gives up

The group search is bounded, so on a large and poorly-matching file it stops
looking before it has found every possible grouping. That is a deliberate
trade, and it is worth being precise about which way it errs.

It errs towards *under*-reporting matches. An exhausted budget means some
genuine one-to-many groupings go unfound, so their entries are listed as
outstanding for the reviewer to look at. It never invents a match, and the
residual still has to come to nil before the reconciliation is accepted. An
unfound grouping is visible work; a wrong match is not.

The measured position, on synthetic files where every bank line is a lodgement
of two to four cash book receipts and nothing carries a reference:

| Lodgements | Found | Time |
|---:|---:|---:|
| 10 | 10 / 10 | 17 ms |
| 50 | 22 / 50 | 286 ms |
| 150 | 20 / 150 | 643 ms |
| 400 | 11 / 400 | 537 ms |

Recall falls away as the file grows because the number of *coincidental*
subsets that also sum to a target grows much faster than the number of real
ones, and the search caps how many it will offer per target. That cap is
right -- a target that can be made up a dozen ways is not evidence of anything
-- but it means a very large file of undocumented lodgements is not
reconciled for you. Statements that quote a lodgement reference, which most
do, do not have this problem: the reference settles the grouping.

`TOTAL_GROUP_SEARCH_BUDGET` in `recon/core.py` is the dial. Raising it buys
recall and costs time roughly in proportion.

## 17. Suggested rebalance of the team split

Member 3 owns Modules 3, 5, 8 and 9 *plus* the entire desktop interface, while
Member 1 owns two modules that both complete early. Moving Module 9 (the Excel
exporter, which is mechanical and self-contained) and the interface shell to
Member 1 evens the load without disturbing the ownership of the difficult
domain work.
