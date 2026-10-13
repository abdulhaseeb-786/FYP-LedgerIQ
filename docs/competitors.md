# Competitive position

Written for the defence, where the first hard question is usually some form of
"Nanonets already does this, so what is the contribution?" The honest answer is
that nothing in this document's market map does what LedgerIQ does, but the
reason is narrower and more defensible than "our product is better" — and a
panel will find the weak version of that claim in about thirty seconds.

The argument is: **four categories of tool exist, each solves one segment of
the statutory audit pipeline, none of them crosses the two constraints that
define the Pakistani mid-tier firm — the Fifth Schedule as an output format,
and a client ledger that is not permitted to leave the building.**

Prices are as published in September 2026 and are quote-based almost
everywhere; treat them as order-of-magnitude, not as quotations. Sources are
listed at the end.

---

## 1. The market map

### Category A — Document extraction (the "Nanonets" class)

Nanonets, Rossum, Docsumo, Klippa, Veryfi, Mindee.

These read a document and emit structured fields. They are genuinely good at
it, and they are the tools the FYP proposal was pointing at.

What they are not: they have **no model of accounting**. Nanonets will extract
a table from a scanned trial balance and hand back rows. It does not know that
debits must equal credits, cannot tell you which figure is likely wrong when
they do not, has never heard of the Fifth Schedule, and will not produce a
balance sheet. The output is an input to the actual work.

Nanonets moved to consumption pricing in 2026: prepaid credits drawn down per
workflow block — roughly $0.02 per run for simple operations and $0.10 for
standard AI operations, with a realistic classify → extract → validate → export
pipeline touching several blocks per document. Every page is uploaded to their
infrastructure.

### Category B — Audit analytics (the "MindBridge" class)

MindBridge Ai, Inflo, Validis, Caseware IDEA.

These ingest a general ledger and score transactions for risk — anomaly
detection, unusual postings, Benford-style digit analysis. This overlaps
LedgerIQ's Module 8 directly and does it more maturely.

Two gaps. First, they start **after** the data is already clean and in a
system: they assume a queryable GL export, not a scanned trial balance from a
client running a 2009 copy of Tally. Second, MindBridge is SaaS — deployment
type is listed as SaaS only, pricing quote-based. For a firm whose engagement
letter forbids transferring client records offshore, that is not a pricing
objection, it is a disqualification.

### Category C — Working papers and statement drafting (the "Caseware" class)

Caseware Working Papers, CCH ProSystem *fx*, Thomson Reuters Onvio, IRIS,
Silverfin.

The incumbent, and the most serious competitor. Caseware takes a trial balance
through mapping, lead schedules and into IFRS / IFRS-for-SMEs financial
statements, imports from 60+ accounting packages, and is used by roughly a
quarter of a million people in over 130 countries.

This is the one to take seriously, and the honest position is:

- **Caseware does the compilation half better than we will.** Thirty years of
  regulatory content, jurisdiction-specific statement templates, and a
  disclosure checklist engine we are not going to reproduce.
- **It does not do the reading half at all.** The trial balance must already be
  in a machine-readable form. Its import list is accounting packages, not
  scanned paper — and the input a Pakistani mid-tier firm actually receives is a
  PDF, a photograph, or a spreadsheet somebody typed by hand.
- **Its Pakistan-specific content is thin.** Caseware's statement templates are
  built per-jurisdiction; Pakistan is not one of the well-served ones, so firms
  end up hand-building Fifth Schedule formats in Excel anyway.

### Category D — Excel-native audit tooling (the "DataSnipper" class)

DataSnipper, Suralink, AuditBoard.

DataSnipper lives inside Excel and cross-references source documents against
workpapers — the closest thing to LedgerIQ's provenance model that exists
commercially. Estimated around $64 per user per month, quote-based, and
reported as hard to justify below roughly ten users.

The relevant fact is that **price point**. A Pakistani mid-tier firm with six
staff is not buying ten seats at $64/month — that is roughly PKR 2.1 lakh a
month before any other tool. This is the economic gap the product sits in.

### Category E — What Pakistani firms actually use today

Excel, and a person. Sometimes Tally or QuickBooks on the client side; the
audit file itself is nearly always a workbook, hand-keyed from whatever the
client provided, cross-cast by a junior.

**This is the real competitor.** Not MindBridge. The displacement argument has
to beat Excel plus a fresh graduate, and that is a much more interesting
argument to make in a defence than beating a $50k/year SaaS platform the target
firm was never going to buy.

---

## 2. Head to head

| | Reads a **scan** | Enforces accounting **identities** | **Fifth Schedule** output | Runs **fully offline** | Realistic cost for a 6-person PK firm |
|---|---|---|---|---|---|
| Nanonets / Rossum | ✅ strong | ❌ none | ❌ | ❌ cloud only | metered per document |
| MindBridge / Inflo | ❌ needs clean GL | partial (analytics) | ❌ | ❌ SaaS | enterprise, quote-based |
| Caseware Working Papers | ❌ needs clean TB | ✅ strong | ⚠️ generic IFRS, not PK | ⚠️ desktop, cloud-leaning | high per seat |
| DataSnipper | ✅ document linking | ❌ none | ❌ | ❌ | ~$64/user/mo, ≥10 seats |
| Excel + a junior | ✅ (a human) | ⚠️ error-prone | ✅ hand-built | ✅ | salary |
| **LedgerIQ** | ✅ | ✅ solver-enforced | ✅ native | ✅ by design | one-off, per machine |

Read the table honestly: **we do not win a single column outright against the
best tool in that column.** Nanonets extracts better. Caseware drafts better.
MindBridge's analytics are more mature. The claim is not superiority on any
axis — it is that **no one else occupies the intersection**, and the
intersection is where the actual job lives.

---

## 3. The three things nobody else does

### 3.1 The Fifth Schedule is the output format, not a template

Every international tool treats the statutory format as configuration.
LedgerIQ treats it as the type system: the 38 reporting lines in
`data/taxonomy/fifth_schedule.yaml` carry `order`, which fixes presentation
sequence, which fixes note numbering. The Companies Act 2017 is compiled in,
not configured in.

This is defensible precisely because it does not generalise. A Pakistani
statutory audit is a small market by global standards, which is exactly why
Caseware has not built it and why a local product can.

### 3.2 The model reads; it is never allowed to do arithmetic

Category A tools hand you extracted numbers and stop. Category B tools score
transactions probabilistically. LedgerIQ splits the pipeline on a hard line:
the model performs extraction and classification, and **deterministic solvers
perform every calculation and every check.** Debits equal credits because a
solver says so, not because a model was confident.

The competitive consequence: when the trial balance is out of balance, we can
say *which figure could explain it* — and say so when more than one could — via
the MILP localiser. No extraction tool does this because none of them models
the constraint. It is also the answer to the panel's inevitable "what if the AI
hallucinates a number" question.

### 3.3 Offline is a feature, not a limitation

Every serious competitor is cloud-first. That is a genuine problem for audit
firms: knowing precisely where client data is stored and processed is a
confidentiality obligation, cybersecurity is now the top-ranked concern in the
IIA's *Risk in Focus 2026*, and fewer than 30% of leaders report feeling ready
for incoming AI governance standards.

For a Pakistani firm the argument is sharper still: uploading a client's
complete general ledger to a US-hosted service is a conversation with the
client that most partners would simply rather not have. LedgerIQ's answer —
nothing leaves the machine, there is no account to create and no server to
trust — removes the conversation entirely.

The cost of that position is real and should be stated: no cross-client
learning, no central model improvement, no telemetry to debug from, and every
model constrained to what a laptop GPU can run. Section 5 returns to this.

---

## 4. Positioning statement

> For Pakistani mid-tier audit firms who receive client records as scanned
> paper and spreadsheets, LedgerIQ is an offline statutory compilation
> workbench that turns those records into a Fifth Schedule financial statement
> pack with a full evidence trail. Unlike document-extraction services, it
> enforces the accounting identities rather than just reading numbers; unlike
> international working-paper suites, it targets the Companies Act 2017
> directly and runs entirely on the firm's own machine.

The two-sentence version for a slide:

> **Nanonets reads the page. Caseware drafts the statements. Neither of them
> does the audit, and neither of them may see the ledger.**

---

## 5. Where we lose — say this before the panel does

A competitor analysis that finds no weaknesses is not believed. These are the
real ones.

| Weakness | Honest response |
|---|---|
| Classification accuracy is 66% top-1 on held-out data | It is 91.5% precise when it commits and 90.8% top-3, and it abstains rather than guessing. See `docs/evaluation.md` and `scripts/coa_eval.py`. |
| No cross-client learning; every install is an island | Deliberate — it is the price of the confidentiality claim. Mitigated by harvesting in-app corrections as local training data. |
| Analytics are far behind MindBridge | True. Module 8 is Benford plus rule-based outliers, not a risk model trained on millions of ledgers. We compete on the pipeline, not on this module. |
| No disclosure checklist engine | True, and it is the largest missing piece versus Caseware. Scoped out deliberately; it is content work, not research. |
| Single-machine deployment does not fit a large firm | Correct, and not the target. The wedge is 3–15 person firms. |
| One taxonomy, one jurisdiction | By design (§3.1). Generalising it is future work, not a defect. |

---

## 6. What would kill this product

Worth having an answer ready.

1. **Caseware ships Pakistan statement templates.** The most likely threat.
   Response: they still cannot read a scan, and they still cannot run offline
   at a price a six-person firm pays.
2. **A frontier model becomes cheap enough to do this end-to-end in one
   prompt.** Response: it still uploads the ledger, and it still cannot be
   asked to guarantee that debits equal credits. The deterministic-solver
   split is the durable part of the design, not the model choice.
3. **SECP mandates a structured digital filing format (XBRL-style).** This
   would remove the extraction problem at its source. Response: it would also
   make the mapping and compilation half more valuable, not less — and the
   taxonomy is already structured for it.

---

## Sources

- [MindBridge platform pricing and deployment — TrustRadius](https://www.trustradius.com/products/mindbridge-ai-auditor/pricing)
- [MindBridge profile — Capterra](https://www.capterra.com/p/170013/Ai-Auditor/)
- [DataSnipper pricing 2026 — Software Finder](https://softwarefinder.com/resources/how-much-does-datasnipper-cost)
- [DataSnipper 2026 pricing and per-user cost — Hayot Expertise](https://hayot-expertise.fr/en/blog/datasnipper-review-2026-pricing-roi-nep-compliance-and-alternatives-for-audit-firms)
- [Nanonets pricing in 2026: plans, per-run costs — Floowed](https://www.floowed.com/insights/nanonets-pricing)
- [Nanonets review, features, pricing — Extend](https://www.extend.ai/resources/nanonets-review-features-pricing-alternatives)
- [Caseware Working Papers — Caseware](https://www.caseware.com/products/working-papers)
- [Caseware Working Papers financial statement software — Caseware Africa](https://www.casewareafrica.com/our-solutions/all-solutions/financial-statement-software-caseware-working-papers/)
- [Audit trends 2026, incl. IIA Risk in Focus — Trullion](https://trullion.com/blog/recent-trends-in-auditing/)
- [Data sovereignty checklist for accounting firms — Open Edge](https://open-edge.io/blog/accounting-firm-data-sovereignty-checklist/)
- [Data security and client confidentiality — AI Accountant](https://www.aiaccountant.com/blog/data-security-and-client-confidentiality)
