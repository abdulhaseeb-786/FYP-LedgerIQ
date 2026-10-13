# LedgerIQ — Figma prototype spec

Measured from `full-page.png` (Figma export, 4520x2900). Seven 1440x900 frames
on a 3-column grid at x = 0 / 1540 / 3080, y = 0 / 1000 / 2000.

Frames 01 and 02 are the same screen in two states: 02 is 01 after
"Accept 710" resolves the flagged figure (red box -> green, totals validated).

## Palette

> **Superseded, in part.** The values below are the measurements taken from the
> Figma export, and the *structure* they describe still holds — which step is
> the ground, which the hairline, which the text. The values themselves were
> later re-pointed to the warm paper and obsidian palette shared with the web
> property in `site/assets/app.css`, so that the site and the application read
> as one product. Read this section as the record of where the structure came
> from, and `desktop/src/index.css` as the current values.


Sampled as modal colour over flat patches, so these are exact, not eyeballed.

| Role | Hex |
|---|---|
| Pane / card ground | `#ffffff` |
| Subtle fill (table headers, section bands, pills) | `#f7f8f5` |
| Document canvas (behind the page) | `#dde1d9` |
| Hairline / border / divider | `#d5dad2` |
| Text primary | `#182029` |
| Text muted | `#4b5563` |
| Brand green (logo, active tab, primary button) | `#183f2e` |

Status, as ink + wash pairs:

| Status | Ink | Wash | Row tint |
|---|---|---|---|
| Positive / matched | `#1f7a4d` | `#e3f1e9` | — |
| Negative / flagged | `#b3261e` | `#fbe7e5` | `#fff6f5` |
| Informational / adjustment | `#2456a6` | `#e6edf9` | — |
| Caution / partial | `#a36a00` | `#fbf0d6` | `#fffbf0` |

Chart: observed bars `#5078b8`, deviation bar `#b3261e`.
JSON viewer ground `#1e2a35`.

## Geometry

| Element | Size |
|---|---|
| Top bar | 48px, white, 1px `#d5dad2` bottom hairline |
| Pane header | 33px, title left, muted meta right |
| Bottom dock | 52px, 1px top hairline |
| Table header row | ~27px, `#f7f8f5` ground |
| Section band | 24px, `#f7f8f5` ground |
| Data row (statements grid) | 25px |
| Data row (bank recon) | 27px |

Radii: pills fully rounded; cards and buttons ~6-8px; badges ~4px.

## Type

One neutral grotesque throughout, with tabular figures for every money column.
The prototype does not use a monospace or a serif anywhere it shows.

Measured cap heights -> sizes: table header 12px, body 13px, pane title 13px
semibold, wordmark ~15px semibold, inspector display figure ~40px.

Note: the prototype never opens the Balance sheet / Profit & loss tabs, so it
says nothing about the serif statement face. That register is kept.

## Screens

1. **Statements (M1-2-3)** — three panes: source document (505px) | working
   trial balance | audit inspector (290px). Flagged row carries a blue wash and
   a red `Δ 90,000 · unread` badge; adjustment figures are blue; `AJE-nn` and
   `Tax check` badges sit in the adjusted column.
2. **Ingest & scan (M7)** — dropzone over a file list with per-file progress
   bars and status pills; right side is a pre-flight panel: four stat cards, a
   receipt preview with the flagged line boxed in red, and a dark JSON viewer.
3. **Bank reconciliation (M4)** — bank statement | cash book | reconciliation
   statement. Leading dot per row encodes Exact / Fuzzy / Bank-only / Book-only.
4. **Tax & WHT (M5)** — WHT table over a sales-tax table, plus a right rail of
   rate-matrix cards.
5. **3-way match (M6)** — PO | GRN | supplier invoice, rows colour-coded by
   match status with a left accent bar; variance stat cards below the invoice.
6. **Audit analytics (M8)** — four ratio cards, a Benford's law bar chart, and
   a scored journal-entry risk list.

## Checking a screen against this

`desktop/harness.html` mounts the real workspace against the fixtures the tests
use, with no backend, licence, or signed-in user. Vite's build input defaults to
`index.html`, so it is served in development and emitted by nothing.

```bash
cd desktop && npm run dev
# then, per screen:
#   http://localhost:5173/harness.html?screen=bank
#   http://localhost:5173/harness.html?screen=three-way&theme=dark
```

`screen` takes any workspace module (`compilation`, `working-files`, `bank`,
`tax`, `three-way`, `journals`, `team`) plus `sign-in` and `engagements`.
`theme` is `light` or `dark`, and is pinned rather than merely applied — the
top bar resolves "system" against `prefers-color-scheme`, which a headless
browser reports as dark.

The harness presses each module's run button on mount, because every review
module opens on the form that runs it and the report is the half worth
comparing.

## Where this departs from the prototype, and why

The prototype is seven frames of a happy path. Five things it does not cover
had to be decided rather than copied.

1. **Team is not in the module bar.** The prototype shows six modules and the
   bar is full at 1440px; a seventh item pushed Audit analytics off the end.
   Team is not a module and is read once when an engagement is set up, so it
   moved into the engagement menu.
2. **The engagement chevron opens a menu.** The prototype draws a chevron and
   no menu. Leaving the engagement, changing a password, the theme and signing
   out have nowhere else to go once the bar is one row, so they collect there.
3. **No line totals on the 3-way match.** The prototype shows a Total column.
   The service returns a quantity and a unit price but not a line value, and
   this interface never does arithmetic on a figure -- a number multiplied in
   the browser is one no working paper can be tied back to.
4. **Bank reconciliation panes are Matched / Reconciling items / Statement**,
   not two raw ledgers and a statement. The service returns matches and
   reconciling items; it does not return the statement and cash book as line
   lists, and inventing them was not an option.
5. **The tax rail carries exposure, not a rate matrix.** There is no
   rate-matrix endpoint. The rail holds the figures the service does return,
   and states the point the prototype's rail was making: rates are a
   client-configurable table resolved by transaction date.

Every screen keeps the empty and not-yet-run states the prototype has no need
to draw.
