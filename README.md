# LedgerIQ

Compiles a statutory financial statement pack from messy financial documents,
entirely on the machine it runs on. No cloud API sees a client ledger.

The idea is a division of labour. A small vision model reads pixels and is
never allowed to do arithmetic; deterministic solvers enforce the accounting
laws and, when a check fails, work out which figure could be responsible. That
is what separates this from asking a language model to read a balance sheet:
the model's job ends at character recognition.

```
 scanned or exported documents
              │
        ┌─────▼──────┐
        │  M7 Ingest │  PDF text layer · spreadsheet · quantised vision model
        └─────┬──────┘
              │ rows + bounding boxes
        ┌─────▼──────────────────────────────┐
        │  Symbolic verifier                 │  parity, roll-ups, printed totals
        │  error localisation                │  which cell could be wrong, ranked
        └─────┬──────────────────────────────┘
              │
        ┌─────▼──────┐   ┌──────────────┐   ┌──────────────┐
        │ M1 Chart   │──▶│ M2 Year-end  │──▶│ M3 Statutory │
        │ of accounts│   │ adjustments  │   │ statements   │
        └────────────┘   │ (DAG)        │   │ and notes    │
                         └──────────────┘   └──────┬───────┘
              ┌────────────┬───────────┬───────────┤
        ┌─────▼─────┐┌─────▼─────┐┌────▼─────┐┌────▼──────┐
        │ M4 Bank   ││ M5 Tax    ││ M6 3-way ││ M8 Audit  │
        │ recon     ││ WHT / GST ││ matching ││ analytics │
        └───────────┘└───────────┘└──────────┘└───────────┘
                                                   │
                                            ┌──────▼──────┐
                                            │ M9 Excel    │  live formulas
                                            │ workpapers  │
                                            └─────────────┘
```

## Installing

The shipped product is a single Windows installer that carries its own Python
runtime; nothing needs to be installed first. See
[`docs/deployment.md`](docs/deployment.md) for what an administrator does on
day one — bootstrap the first account, install the licence, take the first
backup.

## Running from source

```bash
# backend
cd backend
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"     # .venv/bin/python on Unix
.venv/Scripts/python -m ledgeriq bootstrap --email you@firm.pk --name "Your Name"
.venv/Scripts/python -m ledgeriq serve               # http://127.0.0.1:8000

# workspace, in a second terminal
cd desktop
npm install
npm run dev                                          # http://localhost:5173
```

`python scripts/walkthrough.py --email you@firm.pk --password <one-time>` drives
the whole product through HTTP and is the quickest way to see every module run.

The vision backend is optional and needs CUDA:

```bash
.venv/Scripts/python -m pip install -e ".[vision]"
set LEDGERIQ_VISION_MODEL=<a checkpoint you have downloaded>
```

Everything else — spreadsheets, PDFs with a text layer, every solver, the whole
test suite — runs on CPU with nothing downloaded.

## Building an installer

```bash
cd backend  && pyinstaller ledgeriq.spec --noconfirm   # frozen backend
cd ../desktop && npm run dist                          # installer in release/
```

The Electron shell starts the backend as a child process and stops it when the
window closes, so nothing is left listening afterwards.

## Layout

```
backend/
  ledgeriq/
    money.py          Decimal arithmetic. No float touches a monetary figure.
    ledger.py         Accounts, trial balances, double entries.
    errors.py         The failure taxonomy every error is expressed in.
    limits.py         Every resource ceiling, in one place.
    safety.py         Accepting a file from outside: bombs, spoofing, traversal.
    paths.py          Where data and storage live, from source and frozen.
    auth/             Passwords, sessions, roles, separation of duties.
    verify/           The symbolic half: invariants and error localisation.
    ingest/           M7. Backends, table reconstruction, page stitching.
    datasets.py       Reading the working files the review modules need.
    coa/              M1. Statutory taxonomy and the account matcher.
    adjustments/      M2. Period-end schedules and the dependency graph.
    statements/       M3. Statement compiler and the numbered notes tree.
    recon/            M4 and M6. One set-packing matcher, two cost functions.
    tax/              M5. Effective-dated rate tables, WHT and sales tax.
    analytics/        M8. Benford, ratios, isolation forest.
    export/           M9. OpenXML workbook with live formulas.
    service.py        Engagement orchestration, with permission checks.
    workflows.py      The four review modules, end to end.
    locking.py        Serialising work on one engagement.
    licensing.py      Offline Ed25519 licence verification.
    db/               Models, sessions, migrations.
    api/              FastAPI surface: 43 endpoints.
    cli.py            bootstrap, backup, restore, doctor, support-bundle.
  data/               Taxonomy and tax rates, as YAML. Not code.
  tests/              486 tests. No network, no GPU.
desktop/              React + Electron workspace. 49 rendering tests.
site/                 The static landing page. No build step; open index.html.
docs/                 Deployment, security, evaluation, decisions.
```

## The part that is actually novel

When a trial balance does not balance, the system does not guess which figure
is wrong. It solves for the smallest set of cells whose correction would
satisfy every invariant at once, enumerates the alternative solutions of the
same size, and ranks them by how closely each correction resembles a real
scanning error — a single misread digit, a transposition, a missed
parenthetical negative.

The honest part is what happens next. With one failing constraint, several
figures explain the imbalance equally well, and the system says so rather than
picking one:

```
parity alone                 4 candidates, the true one ranked second
+ one printed subtotal       2 candidates, the true one first at 0.95
```

Adding independent evidence — printed subtotals, page carry-forwards, note
schedules — narrows the candidate set. That is why the extractor keeps subtotal
rows instead of discarding them, and it is the reason the re-scan loop knows
where to point the camera.

## Tests

```bash
cd backend  && .venv/Scripts/python -m pytest     # 486
cd desktop  && npm test                           # 49
```

They cover behaviour rather than plumbing: that a credit balance on a bank
account becomes an overdraft, that the participation fund is charged before tax
and tax on what is left, that a note disagreeing with the face of the statement
blocks the pack from being issued, that the withholding threshold applies to
the aggregate rather than to each payment, that a stranger cannot learn an
engagement exists, and that a zip bomb named `.xlsx` is refused.

`scripts/benchmark.py` measures the two combinatorial paths. On the target
machine, a 10,000-row chart ingests in 0.6 s, maps in 2.5 s and localises an
error in 0.1 s; a month of bank activity with 1,900 entries reconciles in 20 s.

## Known limits

- The Fourth Schedule (listed companies) is not implemented; the Fifth Schedule
  is. Adding it is a YAML file, not a release.
- Cash flow statements are not compiled. The indirect method needs a prior
  period, and fabricating one would be worse than omitting the statement.
- The vision backend is written against a configurable checkpoint and has not
  been benchmarked. See [`docs/evaluation.md`](docs/evaluation.md) for what that
  measurement needs to look like before any accuracy claim is made.
- Two compensating errors leave every linear invariant satisfied and are not
  detectable by this method. That is a property of the approach, not an
  omission, and it is stated rather than hidden.
- Bound to loopback with no TLS of its own. Exposing it on a network needs a
  reverse proxy that terminates TLS; the launcher refuses to bind beyond
  loopback until an operator acknowledges that.
