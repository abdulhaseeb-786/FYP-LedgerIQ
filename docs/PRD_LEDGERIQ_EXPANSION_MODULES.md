# Product Requirements Document (PRD): LedgerIQ Autonomous Accounting & Audit Platform Expansion

**Document Version:** 2.0.0  
**Target Standard:** IFRS for SMEs, Companies Act 2017 (Fourth & Fifth Schedules), ISA 520 / ISA 240  
**Target Architecture:** Service-Ready Modular Monolith (FastAPI + SQLAlchemy + PostgreSQL + Redis + Next.js / React / Univer)  
**Execution Profile:** Hybrid Edge (Local Consumer GPU RTX 3050/3070 4-8GB VRAM + Deterministic CPU Solvers)  
**Status:** Approved for Implementation Planning  

---

## 1. Executive Summary & Vision

LedgerIQ Studio is an autonomous, neuro-symbolic financial intelligence platform engineered to eliminate 80%+ of manual transcription, compilation, and audit reconciliation friction in professional corporate accounting and statutory audit engagements. 

Existing solutions fail because they either treat documents as disconnected bounding boxes (dropping negative parenthetical polarity and mangling multi-page carryforwards) or rely on autoregressive Large Language Models (LLMs) that hallucinate numbers, violating strict accounting conservation laws ($\sum \text{Debits} \ne \sum \text{Credits}$). 

This PRD specifies the major architectural expansion of LedgerIQ across four interdependent pillars:
1. **Reverse Financial Statement De-compiler ($FS \rightarrow TB$):** Reconstructing balanced trial balances and supporting sub-schedules from published statutory statements.
2. **Multi-Way Document Reconciliation Engine:** Executing 2-way, 3-way, and payment-settlement bipartite matching across Purchase Orders, Invoices, and Bank Disbursements.
3. **Continuous Statement & Ledger Digitizer (100% Mathematical Verifiability):** Ingesting dense multi-page transaction feeds (e.g., 48-page bank statements) with deterministic running-balance proofs and closed-loop visual disambiguation.
4. **In-App Universal Spreadsheet Engine ("Excel-in-the-Loop"):** Embedding a native, canvas-rendered, copy-paste-enabled spreadsheet environment allowing accountants to manipulate data, trigger pipeline modules, and export dynamic OpenXML workpapers.

---

## 2. Unvarnished Reality Checks & Engineering Truths (No Sugarcoating)

Before committing to code, the following domain, mathematical, and algorithmic realities must be explicitly acknowledged and addressed.

### 2.1. Document Inventory Clarification
* **Observation:** The project prompt references *"these are the two docs i have added"*, but the workspace contains **three** distinct documents across two operational domains:
  1. `data/AccountStatement sample.pdf`: A 48-page real-world bank account statement from Bank Alfalah (Galaxy Aviation Travel, PKR, 2025–2026, Opening: PKR 667,371.81, Closing: PKR 10,329,060.65, ~2,000+ line transactions).
  2. `data/Invoice 1.pdf`: A 1-page commercial sales/purchase invoice (Fahad Invoice #1, PO 45666-01, Bill To: Ali Rawalpindi, Paid: US$ 234,565.00, Balance Due: -US$ 234,565.00). Note: Contains an intentional or synthetic anomaly of 0 line item total with a negative balance due.
  3. `data/Purchase-Order-Template.pdf`: A 1-page standard corporate procurement Purchase Order template (PO Number, Vendor, Shipping terms, Line items with Qty, Unit Price, Tax, Total).
* **Architectural Impact:** The system must handle two fundamentally different document pipelines: **Transaction Flow Ingestion** (`AccountStatement sample.pdf`) and **Commercial Document Matching** (`Invoice 1.pdf` $\leftrightarrow$ `Purchase-Order-Template.pdf`).

### 2.2. The Fallacy of "100% Raw OCR Accuracy" vs. "100% Mathematical Invariant Verifiability"
* **The Reality:** **No vision model or OCR engine on earth achieves 100.0% raw character accuracy** on arbitrary, multi-page scanned PDFs. OCR engines (Tesseract, PaddleOCR, MonkeyOCR, Claude, GPT-4o) suffer from optical character confusion: `$8$` vs `$3$`, `$0$` vs `$6$`, `$1$` vs `$7$`, or decimal drift (`100,00` vs `10,000`). Claiming 100% raw visual accuracy in an audit defense will be immediately rejected.
* **The Engineered Solution:** LedgerIQ achieves **100% Mathematical Verifiability** by wrapping perception in a deterministic **Linear Invariant Solver**:
  $$\text{Balance}_t = \text{Balance}_{t-1} + \text{Credit}_t - \text{Debit}_t \quad (\forall t \in [1, N])$$
  $$\text{Opening Balance} + \sum_{t=1}^N \text{Credits}_t - \sum_{t=1}^N \text{Debits}_t = \text{Closing Balance}$$
  $$\text{PageEndBalance}_k \equiv \text{PageStartBalance}_{k+1}$$
  If an OCR engine reads a digit incorrectly, the invariant equation breaks ($\Delta \ne 0.00$). The symbolic engine isolates the exact faulty row, computes the required residue $\Delta$, evaluates single-digit optical candidate swaps satisfying $\Delta$, and crops the localized cell back to the visual engine for automated re-scan or 1-click human verification. The output ledger is **100% mathematically certified**.

### 2.3. A Bank Statement Is NOT a Trial Balance
* **The Reality:** A bank statement represents **a single ledger account** (`Cash at Bank` / `Asset: 1010`). You **cannot** produce a full corporate Trial Balance from a bank statement alone, because a Trial Balance requires all five financial statement elements: Assets, Liabilities, Equity, Revenue, and Operating Expenses.
* **The Engineered Solution:** To convert a raw bank statement into a Trial Balance, the system must implement a **Transaction Counterpart Classifier**:
  - The bank statement provides the Cash leg: $\text{Dr. Bank}$ or $\text{Cr. Bank}$.
  - The classifier infers the offsetting counterpart leg:
    - *"With-Holding Tax"* $\rightarrow$ $\text{Dr. Advance Income Tax (Asset)}$
    - *"Debit Card/POS Baku"* $\rightarrow$ $\text{Dr. Travel & Entertainment Expense}$
    - *"CHQ Transfer TRAVEL NATION"* $\rightarrow$ $\text{Dr. Accounts Payable (Travel Nation)}$
    - *"Cash Deposit UMAIR"* $\rightarrow$ $\text{Cr. Accounts Receivable / Customer Advances}$
    - *"Card Trxn Chgs + FED"* $\rightarrow$ $\text{Dr. Bank Charges & Sales Tax Expense}$
  - Only when all single-entry bank rows are expanded into double entries can a full, balanced Trial Balance ($\sum \text{Debits} \equiv \sum \text{Credits}$) be compiled.

### 2.4. Reversing Financial Statements: An Ill-Posed Inverse Problem
* **The Reality:** Compiling financial statements from a Trial Balance is a **many-to-one aggregation** ($N$ accounts $\rightarrow$ $M$ line items, where $N \gg M$). Mathematically, the reverse mapping ($FS \rightarrow TB$) is an **underdetermined inverse problem** with infinite mathematical solutions if only the face of the Balance Sheet and P&L is provided.
* **The Engineered Solution:** LedgerIQ decomposes financial statements via a **3-Tier Stratified Reconstruction Model**:
  1. *Tier 1 (Deterministic Schedule De-aggregation):* Parses the **Notes to the Financial Statements** (Notes 4–12 in Companies Act 2017). Line items (e.g., "Trade and other payables") are broken down into their statutory disclosure schedules (Trade Creditors, Accrued Liabilities, Advances from Customers, Retention Money). This yields a **Statutory Schedule Trial Balance** with 100% deterministic precision.
  2. *Tier 2 (Chart-of-Accounts Prior Mapping):* Matches decomposed schedules against historical client Chart of Accounts or standard industry COA templates using semantic vector cosine similarity.
  3. *Tier 3 (Constrained Entropy Minimization Solver):* Where sub-accounts are unknown, a Linear Programming solver generates the most parsimonious balanced sub-ledger distribution satisfying all note totals and polarity constraints.

### 2.5. Excel Engine in Web Browser: Scale & Computation Boundaries
* **The Reality:** Rendering 50,000 cells with live JavaScript formulas on the client browser crashes UI threads and creates latency.
* **The Engineered Solution:** Utilize a canvas/virtualized-DOM spreadsheet grid (Univer Architecture). Formula evaluation and heavy batch computations (NLP classification, MILP bipartite reconciliation, parity balancing) run asynchronously on the FastAPI/Celery backend, while the web grid acts as the high-speed interactive presentation, editing, and staging viewport.

---

## 3. High-Level System Architecture & DAG Pipeline

The platform follows a unified Directed Acyclic Graph (DAG) pipeline orchestrating document ingestion, symbolic verification, in-app grid manipulation, forward/reverse compilation, and reconciliation:

```mermaid
flowchart TD
    subgraph INGESTION ["1. Ingestion Layer"]
        A1["Raw Bank PDFs<br>(AccountStatement.pdf)"]
        A2["Commercial Docs<br>(PO & Invoice.pdf)"]
        A3["Financial Statement PDFs<br>(Balance Sheet + Notes)"]
        A4["Direct Excel / CSV<br>(User Drop / Copy-Paste)"]
    end

    subgraph DIGITIZER ["2. Ledger Digitizer & Symbolic Verifier"]
        B1["Table & Bounding Box Parser"]
        B2["Running Balance Invariant Engine<br>(Bal_t = Bal_{t-1} + Cr - Dr)"]
        B3["Closed-Loop Disambiguation<br>(Visual Crop Re-scan)"]
        B1 --> B2 --> B3
    end

    subgraph WORKBENCH ["3. Universal Interactive Grid (Univer Engine)"]
        C1["In-App Virtualized Spreadsheet Canvas"]
        C2["Clipboard Bridge (Copy/Paste Excel)"]
        C3["Live Formula Engine (=SUM, =SUMIF)"]
        C1 <--> C2
        C1 <--> C3
    end

    subgraph RECONCILIATION ["4. Multi-Way Reconciliation Engine"]
        D1["Bipartite Graph Formulation"]
        D2["MILP Solver (Tolerance, Dates, Qty)"]
        D3["Exception & Variance Classifier<br>(Price, Qty, Timing)"]
        D1 --> D2 --> D3
    end

    subgraph REVERSE_ENGINE ["5. Reverse FS De-compiler"]
        E1["Statement Face & Notes Parser"]
        E2["Tier 1: Schedule Decomposition"]
        E3["Tier 2: COA Prior & LP Solver"]
        E1 --> E2 --> E3
    end

    subgraph FORWARD_ENGINE ["6. Forward FS Compiler (Existing Module 3)"]
        F1["Fifth Schedule Taxonomy Classifier"]
        F2["Parity Balancer (Heuristics 1-3)"]
        F3["Notes Synthesizer (Notes 4-12)"]
        F1 --> F2 --> F3
    end

    subgraph EXPORT ["7. Dynamic OpenXML Exporter"]
        G1["7-Tab Working Paper Pack (.xlsx)"]
        G2["Post-Export Workbook Formula Audit"]
        G1 --> G2
    end

    A1 --> B1
    A2 --> D1
    A3 --> E1
    A4 --> C1

    B3 -->|Verified Ledger| C1
    B3 -->|Single-Entry Cash Feed| F1
    E3 -->|Reconstructed TB| C1
    D3 -->|Reconciliation Matrix| C1

    C1 -->|Stage Unadjusted TB| F1
    C1 -->|Stage Cross-Docs| D1
    F3 --> G1
```

---

## 4. Module Specifications

---

### Module A: Multi-Page Statement & Ledger Digitizer (100% Mathematical Verifiability)

#### A.1. Purpose & Scope
Ingest complex, multi-page financial transaction tables from digital and scanned PDFs (specifically targeting bank statements such as `data/AccountStatement sample.pdf` with 48 pages and thousands of rows, general ledgers, and vendor accounts). Produce clean, tabular, mathematically certified transaction records.

#### A.2. Ingestion & Perception Engine
* **Format Support:** Vector PDFs (embedded font stream extraction via `pdfplumber`), rasterized scans (150–300 DPI images), and hybrid multi-page documents.
* **Layout Decomposition:**
  - Dynamic table header detection: Locates row anchors for `Transaction Date`, `Value Date`, `Reference No`, `Description`, `Debit`, `Credit`, `Balance`.
  - Continuation handling: Tracks tables across page breaks, automatically ignoring recurring page headers, branch footers, disclaimers, and running watermarks.
  - Multi-line description coalescing: When transaction narratives wrap across multiple physical lines (e.g., Raast IBAN, 1-LINK Switch metadata), child text lines are concatenated into the parent transaction record before parsing numerical columns.

#### A.3. Symbolic Continuous Running Balance Solver
* Every transaction row $t \in [1, N]$ is subjected to non-negotiable arithmetic conservation:
  $$\Delta_t = \text{Balance}_{t-1} + \text{Credit}_t - \text{Debit}_t - \text{Balance}_t$$
* **Multi-Page Carryforward Invariant:**
  $$\Delta_{\text{page}} = \text{Balance}_{\text{last-row}}(\text{Page } k) - \text{Balance}_{\text{first-row}}(\text{Page } k+1)$$
* **Global Boundary Invariant:**
  $$\Delta_{\text{global}} = \text{Opening Balance} + \sum_{t=1}^N \text{Credit}_t - \sum_{t=1}^N \text{Debit}_t - \text{Closing Balance}$$

#### A.4. Closed-Loop Error Disambiguation & Self-Correction
When $\Delta_t \ne 0.00$:
1. **Localization:** The engine identifies the exact row index $t$ and spatial bounding box on page $k$.
2. **Residue Analysis:**
   - If $\Delta_t \pmod{9} == 0$: Flag transposition error (e.g., OCR read $54$ instead of $45$, or decimal shift).
   - If $|\Delta_t| \in \{1, 2, 5, 10\}$: Test optical confusion substitutions:
     - $3 \leftrightarrow 8$ (residue $\pm 5$)
     - $0 \leftrightarrow 6$ (residue $\pm 6$)
     - $1 \leftrightarrow 7$ (residue $\pm 6$)
     - $5 \leftrightarrow 6$ (residue $\pm 1$)
3. **Automated Visual Crop Re-scan:** The engine crops the cell bounding box, passes it to the local vision model (`MonkeyOCRv2` / `OvisOCR2`) with targeted high-contrast thresholding.
4. **Human-in-the-Loop Fallback:** If arithmetic parity cannot be resolved automatically, the UI highlights the cell in red on the grid, displays the magnified document crop directly adjacent in Pane 3, and lets the accountant confirm the correct digit in 1 click.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant PDF as PDF Stream / Image
    participant Digitizer as Document Digitizer Service
    participant Solver as Symbolic Invariant Solver
    participant VLM as Local Vision Engine
    participant UI as Interactive Grid

    User->>Digitizer: Upload AccountStatement sample.pdf (48 pages)
    Digitizer->>PDF: Extract tabular stream & bounding boxes
    Digitizer->>Solver: Stream transactions (Dr, Cr, Running Bal)
    Solver->>Solver: Evaluate Bal_t = Bal_{t-1} + Cr_t - Dr_t
    alt Invariant Holds (Δ = 0.00 across all 48 pages)
        Solver->>UI: Emit 100% Mathematically Verified Ledger
    else Invariant Fails (Δ_t != 0.00 at row 142)
        Solver->>Digitizer: Flag Row 142 Bounding Box + Residue Δ
        Digitizer->>VLM: Request localized crop re-scan with digit constraints
        VLM-->>Solver: Return candidate digits
        alt Candidate resolves Δ_t to 0.00
            Solver->>UI: Auto-correct row & mark RECOVERED_PARITY
        else Ambiguity persists
            Solver->>UI: Highlight Row 142 in red + render Crop in Inspector
            User->>UI: 1-Click keystroke confirmation
        end
    end
```

---

### Module B: Transaction Counterpart Classifier & Raw-to-Trial Balance Synthesizer

#### B.1. Purpose & Scope
Transform a single-entry cash/bank ledger (extracted from `AccountStatement sample.pdf`) into a full, balanced double-entry General Ledger and Trial Balance.

#### B.2. Algorithmic Workflow
1. **Transaction Narrative Normalization:**
   - Cleans raw descriptions by stripping banking switch artifacts (e.g., `FRM BAF 02991005501494 247762344982 Thru 1-LINK SWITCH 0101 BAFL` $\rightarrow$ normalized counterparty: `Bank Alfalah Interbank Transfer`).
   - Identifies payment rails: Raast (`ABPAPKKA...`), 1-LINK, POS Debit Card, Clearing Cheque (`CHQ Transfer 00000655`).
2. **Dual-Tier Counterpart Classifier:**
   - *Tier 1: Deterministic Pattern & Keyword Rules:*
     - `With-Holding Tax`, `ADVANCE TAX ON INTL TRANSACTION` $\rightarrow$ `Asset: Advance Tax / WHT Receivable` (`sofp.ca.adv_tax`)
     - `Card Trxn Chgs`, `FED`, `RATE 4.00%` $\rightarrow$ `Expense: Bank Charges & Financial Costs` (`pl.exp.fin_cost`)
     - `CYBER INTERNET SERVI Karachi` $\rightarrow$ `Expense: Communication & Utilities` (`pl.exp.admin.comm`)
     - `EVISA.GOV.AZ BAKU USD` $\rightarrow$ `Expense: Travel & Visa Processing` (`pl.exp.admin.travel`)
     - `CHQ Paid UMAR / UMAIR` $\rightarrow$ `Liability / Equity: Partner Drawings` or `Sub-ledger: Vendor Accounts Payable`
   - *Tier 2: Semantic Vector Embedding Classifier:*
     - Transactions not matched by deterministic regex are vectorized via `all-MiniLM-L6-v2` and matched against the standardized Fifth Schedule Chart of Accounts taxonomy using cosine similarity threshold ($>0.82$).
3. **Double-Entry Journal Generation:**
   - Every transaction generates a balanced pair:
     $$\text{Debit Row} + \text{Credit Row} \equiv 0$$
     - *Example:* Bank payment of PKR 17,394.88 for Baku eVisa:
       - $\text{Credit: Cash at Bank (1010)} = 17,394.88$
       - $\text{Debit: Travel Expense (5040)} = 17,394.88$
4. **Trial Balance Synthesis:**
   - Aggregates all net debits and net credits per account code.
   - Computes ending balances: $\text{Ending Balance}_i = \text{Opening Balance}_i + \sum \text{Debits}_i - \sum \text{Credits}_i$.
   - Verifies global Trial Balance parity:
     $$\sum_{i=1}^M \text{Debit Balances}_i \equiv \sum_{i=1}^M \text{Credit Balances}_i$$

---

### Module C: Reverse Financial Statement De-compiler ($FS \rightarrow TB$)

#### C.1. Purpose & Scope
Allow auditors and corporate analysts to ingest published statutory Financial Statements (Balance Sheet, Profit & Loss Statement, Statement of Comprehensive Income, Cash Flow Statement, and Numbered Disclosure Notes) and reverse-engineer a balanced, detailed Trial Balance and supporting schedule workpapers.

#### C.2. The De-compilation Hierarchy

```mermaid
graph TD
    A["Published Financial Statements<br>(Balance Sheet + P&L Face Lines)"] --> B["Statutory Numbered Notes Parser<br>(Notes 4 to 12 Schedules)"]
    B --> C["Schedule Grouping Ledger (Level 1 TB)<br>Deterministic 1-to-1 Match with Disclosures"]
    C --> D{"Sub-Account Granularity<br>Available?"}
    D -- Yes: Prior Period COA Provided --> E["COA Vector Projection & Ratio Matching"]
    D -- No: Pure Face + Notes Only --> F["Constraint Satisfaction LP Solver<br>(Entropy Minimization / Uniform Split)"]
    E --> G["Full Reconstructed Working Trial Balance"]
    F --> G
    G --> H["Auditor Review & Interactive Override Drawer"]
```

#### C.3. Three-Tier De-compilation Architecture

##### Tier 1: Deterministic Schedule Disaggregation (Notes-Driven)
* Under Fifth Schedule statutory presentation, face lines are strictly supported by disclosure schedules:
  - Line `Property, plant and equipment` $\rightarrow$ Decompiled from Note 4 (Freehold land, Buildings, Plant & Machinery, Vehicles, Office Equipment).
  - Line `Trade debts` $\rightarrow$ Decompiled from Note 8 (Considered good, Considered doubtful, Provision for doubtful debts).
  - Line `Trade and other payables` $\rightarrow$ Decompiled from Note 10 (Trade creditors, Accrued liabilities, Advances from customers, Withholding tax payable).
  - Line `Administrative expenses` $\rightarrow$ Decompiled from Note 12 (Salaries & wages, Rent & rates, Utilities, Legal & professional, Depreciation).
* **Deterministic Output:** Creates a **Grouped Schedule Trial Balance** where every disclosure note line becomes a certified ledger account holding exact, published numbers.

##### Tier 2: Chart of Accounts (COA) Prior Projection
* When the client provides a prior year Trial Balance or standard industry COA:
  - Maps decompiled disclosure balances to individual sub-accounts using historical account proportions:
    $$\text{Balance}_{i, \text{sub}} = \text{Balance}_{\text{Note Schedule}} \times \left( \frac{\text{PriorYear}_{i, \text{sub}}}{\sum_{j \in \text{Note}} \text{PriorYear}_{j, \text{sub}}} \right)$$
  - Accounts with known recurring charges (rent, insurance, audit fee) are assigned deterministic fixed anchors.

##### Tier 3: Constrained Optimization / Linear Programming (LP) Solver
* When zero prior COA history is available, the engine formulates sub-account reconstruction as a **Bounded Optimization Problem**:
  $$\min \sum_{i} |x_i - \bar{x}| \quad \text{subject to:}$$
  $$\sum_{i \in \text{Schedule}_k} x_i = \text{ScheduleTotal}_k \quad (\forall k)$$
  $$x_i \ge 0 \quad (\text{for non-contra accounts})$$
  $$\text{Sign}(x_i) \equiv \text{NormalPolarity}(i)$$
  $$\sum \text{Assets} - (\sum \text{Liabilities} + \sum \text{Equity}) = 0$$

#### C.4. Reversal Quality & Audit Confidence Scoring
Each row in the reconstructed Trial Balance is tagged with a transparent confidence badge:
* `CONFIDENCE_DETERMINISTIC_NOTE (1.00)`: Value extracted directly from a statutory numbered note disclosure.
* `CONFIDENCE_PRIOR_PROJECTION (0.85)`: Sub-account balance mathematically modeled from historical prior period weights.
* `CONFIDENCE_SYNTHETIC_SOLVER (0.60)`: Sub-account balance synthesized via LP constraint solver to achieve schedule parity. Requires auditor sign-off.

---

### Module D: Multi-Way Document Reconciliation & Matching Engine

#### D.1. Purpose & Scope
Automate cross-document matching between procurement documents (`Invoice 1.pdf` vs. `Purchase-Order-Template.pdf`), warehouse receipts (GRNs), and banking disbursement transactions (`AccountStatement sample.pdf`).

#### D.2. Matching Topologies

| Topology | Source Documents | Verification Invariants |
| :--- | :--- | :--- |
| **2-Way Match** | Purchase Order $\leftrightarrow$ Supplier Invoice | $\text{Unit Price}_{\text{Inv}} \le \text{Unit Price}_{\text{PO}}$, $\text{Qty}_{\text{Inv}} \le \text{Qty}_{\text{PO}}$, $\text{PO Reference Match}$ |
| **3-Way Match** | PO $\leftrightarrow$ GRN (Goods Receipt) $\leftrightarrow$ Invoice | $\text{Qty}_{\text{Billed}} \le \text{Qty}_{\text{Received}} \le \text{Qty}_{\text{Ordered}}$, $\text{Total}_{\text{Inv}} = \sum (\text{Qty}_{\text{Rec}} \times \text{Price}_{\text{PO}}) + \text{Tax}$ |
| **Settlement Match** | Supplier Invoice $\leftrightarrow$ Bank Account Statement | $\text{Amount Paid}_{\text{Bank}} \equiv \text{Invoice Total} - \text{WHT Deducted} - \text{Discount}$, $\text{Date}_{\text{Bank}} \ge \text{Date}_{\text{Inv}}$ |

#### D.3. Algorithmic Formulation: Bipartite Graph Matching under Constraints
Let $U = \{u_1, \dots, u_m\}$ be the set of PO line items and $V = \{v_1, \dots, v_n\}$ be the set of Invoice line items.
We construct an edge-weighted bipartite graph where the edge weight $W(u_i, v_j)$ represents compatibility:
$$W(u_i, v_j) = w_1 \cdot \text{Sim}_{\text{text}}(\text{Desc}_i, \text{Desc}_j) + w_2 \cdot (1 - \frac{|\text{Price}_i - \text{Price}_j|}{\max(\text{Price}_i, \text{Price}_j)}) + w_3 \cdot \mathbb{I}(\text{ItemNo}_i = \text{ItemNo}_j)$$

The optimal pairing is solved via **Mixed-Integer Linear Programming (MILP)** or the **Hungarian Algorithm**, supporting:
1. **Fractional Delivery / Split Fulfillment:** A single PO item matched across multiple partial invoices ($\sum \text{Qty}_{\text{Inv}, k} = \text{Qty}_{\text{PO}}$).
2. **Tolerance Bands:**
   - Price Variance Tolerance: Configurable (Default: $\pm 0.00\%$ strictly, or $\pm 1.00\%$ for currency exchange adjustments).
   - Date Window Tolerance: $\pm 5$ to $\pm 15$ days between PO Date, Invoice Date, and Bank Settlement Date.
   - Withholding Tax (WHT) Variance: Evaluates whether the payment deducted statutory 4.5% / 11% / 15% regional income tax.

#### D.4. Discrepancy Classification & Audit Action Matrix

```mermaid
flowchart TD
    M[Matched Item Pair] --> C{Evaluate Differences}
    C -->|Price_Inv > Price_PO| E1["RED: Unit Price Overcharge<br>(Variance = (P_inv - P_po) * Q_inv)"]
    C -->|Qty_Inv > Qty_GRN| E2["RED: Quantity Overbill<br>(Invoiced without physical goods receipt)"]
    C -->|Qty_Inv < Qty_PO| E3["YELLOW: Partial Delivery / Backorder<br>(Eligible for partial payment voucher)"]
    C -->|Dates out of range| E4["YELLOW: Timing Anomaly<br>(Invoice dated prior to PO issuance)"]
    C -->|Differences within tolerance| E5["GREEN: Verified Compliant Match<br>(Ready for Payment / Booking)"]
```

---

### Module E: In-App Universal Interactive Spreadsheet Grid ("Excel in App")

#### E.1. Purpose & Scope
Provide a web-native, canvas-rendered, full-fidelity spreadsheet workspace inside the LedgerIQ application. Enable accountants to copy-paste directly from desktop Microsoft Excel, drag-and-drop raw `.xlsx`/`.csv` files, edit cells inline, execute pipeline algorithms directly on the sheet, and download the resulting OpenXML audit workpaper pack.

#### E.2. Engine Architecture: Univer Canvas Engine vs. DOM Competitors

To meet the requirement of *"everything of excel in our app"* without browser crashes:
* **Selected Foundation:** **Univer Core** (Canvas + WebGL-based virtualized rendering, built-in formula calculation engine, native Microsoft Office OpenXML compatibility).
* **Architecture Comparison:**

| Feature | Univer (Recommended) | Handsontable | AG Grid Enterprise | Basic HTML Table |
| :--- | :--- | :--- | :--- | :--- |
| **Rendering** | High-performance Canvas / WebGL | DOM / Virtual Table | Virtual DOM | Standard DOM |
| **Excel Copy/Paste** | Native TSV/CSV + Rich Formatting | Good | Text/TSV only | Extremely fragile |
| **Formula Engine** | 300+ Excel formulas (`SUM`, `SUMIF`, `VLOOKUP`, `XLOOKUP`) | Basic plugins | Computed columns only | None |
| **Multi-tab Workbooks** | Native multi-sheet tabs (`TB`, `P&L`, `BS`, `Notes`) | Requires custom tabs | Flat views only | None |
| **Memory Footprint** | Extremely low (<50MB for 20k rows) | High at 10k+ rows | Moderate | Crashes DOM |

#### E.3. Key Functional Capabilities

1. **Seamless Clipboard Interoperability:**
   - Full bi-directional copy/paste (`Ctrl+C` / `Ctrl+V`) between local Microsoft Excel / Google Sheets and the LedgerIQ web workspace.
   - Automatically preserves tab-delimited structures, negative currency signs `(1,000.00)`, and numeric types without corrupting raw strings.
2. **Drag-and-Drop Ingestion:**
   - Dropping a `.xlsx`, `.xlsm`, or `.csv` file onto the canvas immediately loads all sheets, styling, and formulas.
3. **Contextual Action Ribbon ("Accounting Studio Toolbar"):**
   - *Digitize & Verify:* Ingests PDF scans and streams verified transaction tables directly into a new worksheet tab.
   - *Classify COA:* Triggers Module 1 semantic taxonomy mapping across the active column.
   - *Run Parity Balancer:* Executes Heuristics 1–3 to eliminate debits/credits variance.
   - *Compile Statements:* Takes the active `TB` tab and synthesizes `Balance Sheet`, `P&L`, `Equity`, `CashFlow`, and `Notes 4-12`.
   - *Reverse FS:* Takes an ingested `Financial Statements` sheet and decomposes it into a generated `Reconstructed_TB` tab.
   - *Run Reconciliation:* Takes selected PO and Invoice tabs and generates a `Reconciliation_Matrix` tab.
4. **OpenXML Round-Trip Export:**
   - Single-click **"Export Audit Workpaper Pack (.xlsx)"**.
   - Exports files generated by the backend Python OpenXML compiler (`fyp_module3/exporter`), containing live Excel calculation formulas, standard Fifth Schedule currency masks (`_(* #,##0.00_);_(* (#,##0.00);_(* "-"??_);_(@_)`), top single borders, and double underline totals.

---

## 5. End-to-End User Experience & 3-Pane Desktop Layout

The expanded LedgerIQ interface unifies these modules within a high-density, multi-monitor 3-pane layout:

```
+--------------------------------------------------------------------------------------------------------------------+
| TOP TELEMETRY BAR: Client: Galaxy Aviation Travel (FY26) | Engine: Local Edge RTX 3070 | Parity: Delta = PKR 0.00  |
+----------------------------------------------------+-----------------------------------------------+---------------+
| PANE 1: SOURCE DOCUMENT VIEWER (30% Width)         | PANE 2: INTERACTIVE EXCEL WORKBENCH (50% Width) | PANE 3: AUDIT |
|                                                    | [Sheet Tabs: TB | P&L | SOFP | Notes | BRS]   | INSPECTOR     |
| [PDF Canvas: AccountStatement sample.pdf]          | +-------------------------------------------+ | (20% Width)   |
|                                                    | | A     | B          | C       | D     | E  | |               |
| > Page 1 of 48                                     | | Code  | Title      | Dr (PKR)| Cr    | Note| | [MAGNIFIED    |
| [================================================] | |-------+------------+---------+-------+-----| |  IMAGE CROP]  |
| 01-07-2025 Funds Transfer ... PKR 250,000.00 [GRN] | | 1010  | Bank Alf.. | 10.32M  | -     | N11 | |               |
| 01-07-2025 With-Holding Tax . PKR     869.74 [GRN] | | 2010  | Trade Cred | -       | 4.50M | N10 | | [PKR 869.74]  |
| 01-07-2025 POS Baku USD 61 .. PKR  17,394.88 [GRN] | | 5010  | Travel Exp | 1.25M   | -     | N12 | |               |
|                                                    | |-------+------------+---------+-------+-----| | Conf: 100%    |
| [Interactive Bounding Boxes:                       | | TOTAL |            | 11.57M  | 11.57M|     | | Proof:        |
|  Green = Verified Invariant (Delta = 0.00)         | +-------------------------------------------+ | Bal_t =       |
|  Red   = Discrepancy Flag                          | ACTION RIBBON:                                | Bal_{t-1}+Cr-Dr |
|  Blue  = Active Cell Selection]                   | [Digitize] [Classify] [Balance] [Decompile]   |               |
|                                                    | [Run Reconciliation] [Export Audit Pack]      | WHT Rate: 5%  |
+----------------------------------------------------+-----------------------------------------------+---------------+
| BOTTOM ACTION DOCK:                                                                                                |
| Status: ALL INVARIANTS SATISFIED | Total Volume: PKR 148,290,112.40 | [Download Verified OpenXML Workpapers (.xlsx)]|
+--------------------------------------------------------------------------------------------------------------------+
```

---

## 6. Data Models & API Specifications

### 6.1. SQLAlchemy Database Schema Updates

```python
# backend/app/modules/digitizer/models.py
class ContinuousLedgerRun(Base):
    __tablename__ = "continuous_ledger_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    project_id: Mapped[int] = mapped_column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    document_name: Mapped[str] = mapped_column(String(255), nullable=False)
    total_pages: Mapped[int] = mapped_column(Integer, nullable=False)
    total_transactions: Mapped[int] = mapped_column(Integer, nullable=False)
    
    opening_balance: Mapped[float] = mapped_column(Float, nullable=False)
    closing_balance: Mapped[float] = mapped_column(Float, nullable=False)
    calculated_closing_balance: Mapped[float] = mapped_column(Float, nullable=False)
    
    is_mathematically_certified: Mapped[bool] = mapped_column(Boolean, default=False)
    total_discrepancies_isolated: Mapped[int] = mapped_column(Integer, default=0)
    total_auto_recovered: Mapped[int] = mapped_column(Integer, default=0)
    
    transactions: Mapped[list["BankTransactionRecord"]] = relationship(
        "BankTransactionRecord", back_populates="run", cascade="all, delete-orphan"
    )

class BankTransactionRecord(Base):
    __tablename__ = "bank_transaction_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(Integer, ForeignKey("continuous_ledger_runs.id", ondelete="CASCADE"), index=True)
    
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    line_index: Mapped[int] = mapped_column(Integer, nullable=False)
    txn_date: Mapped[str] = mapped_column(String(50), nullable=False)
    value_date: Mapped[str] = mapped_column(String(50), nullable=True)
    reference_no: Mapped[str] = mapped_column(String(100), nullable=True)
    raw_description: Mapped[str] = mapped_column(Text, nullable=False)
    
    debit_amount: Mapped[float] = mapped_column(Float, default=0.0)
    credit_amount: Mapped[float] = mapped_column(Float, default=0.0)
    reported_balance: Mapped[float] = mapped_column(Float, nullable=False)
    computed_balance: Mapped[float] = mapped_column(Float, nullable=False)
    residual_delta: Mapped[float] = mapped_column(Float, default=0.0)
    
    counterpart_account_code: Mapped[str] = mapped_column(String(100), nullable=True)
    counterpart_account_name: Mapped[str] = mapped_column(String(255), nullable=True)
    bounding_box_coordinates: Mapped[dict] = mapped_column(JSON, nullable=True)
```

```python
# backend/app/modules/reconciliation/models.py
class ReconciliationBatch(Base):
    __tablename__ = "reconciliation_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(Integer, ForeignKey("projects.id", ondelete="CASCADE"))
    reconciliation_type: Mapped[str] = mapped_column(String(50)) # TWO_WAY, THREE_WAY, SETTLEMENT
    
    total_items_source_a: Mapped[int] = mapped_column(Integer)
    total_items_source_b: Mapped[int] = mapped_column(Integer)
    matched_count: Mapped[int] = mapped_column(Integer)
    unmatched_count: Mapped[int] = mapped_column(Integer)
    
    net_variance_amount: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(String(50), default="COMPLETED")
    matches_payload: Mapped[dict] = mapped_column(JSON, nullable=False)
```

### 6.2. RESTful API Contract Endpoints

| Method | Endpoint | Description | Request Payload | Response |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/digitizer/stream-statement` | Ingest multi-page bank statement PDF with continuous running balance checks | `file: UploadFile`, `project_id: int` | `ContinuousLedgerRunResponse` with certified transactions & bounding boxes |
| `POST` | `/api/v1/synthesizer/bank-to-trial-balance` | Classify transactions and synthesize a balanced double-entry TB | `run_id: int`, `default_cash_code: str` | `SynthesizedTrialBalanceResponse` ($\sum D = \sum C$) |
| `POST` | `/api/v1/statements/decompile` | Reverse financial statement sheets/PDF into reconstructed TB | `file: UploadFile`, `prior_tb_file: Optional[UploadFile]` | `DecompiledTBResponse` with schedule breakdowns and confidence ratings |
| `POST` | `/api/v1/reconciliation/match` | Execute 2-way or 3-way matching between PO, Invoice, and Bank records | `po_file: UploadFile`, `invoice_file: UploadFile`, `tolerance_pct: float` | `ReconciliationMatrixResponse` with matched pairs, variances, and flags |
| `POST` | `/api/v1/workbench/export-audit-pack` | Generate live-formula OpenXML workbook from active grid state | `grid_data: JSON`, `entity_name: str`, `period: str` | Downloadable `.xlsx` binary stream |

---

## 7. Critical Missing Modules & Capabilities (What Else Should Be There)

To ensure this platform is robust, defensible for an academic Final Year Project (FYP), and capable of commercial deployment in statutory audit firms, the following four ancillary systems must be integrated:

### 7.1. Module F: Immutable Cryptographic Audit Trail (WORM Hash Chain)
* **The Problem:** In corporate audit and legal verification, financial numbers that can be arbitrarily altered in memory without provenance are inadmissible as evidence.
* **The Requirement:** Every transformation—from raw PDF extraction, to running balance verification, to user cell overrides in the interactive grid—must generate an immutable SHA-256 hash-chained event record. Any manual override of an extracted figure logs the user ID, timestamp, prior value, new value, and reason code.

### 7.2. Module G: Statutory Withholding Tax (WHT) & FBR Annex-C Compliance Matrix
* **The Problem:** In transactions (such as those visible on Page 1 of `AccountStatement sample.pdf`: *"With-Holding Tax 869.74 ADVANCE TAX ON INTL TRANSACTION FILER 5.00%"*), withholding tax rates vary strictly based on filer status (Filer 5% vs. Non-Filer 10%), transaction nature (Goods vs. Services vs. Contracts), and statutory thresholds under the Income Tax Ordinance 2001.
* **The Requirement:** A deterministic Tax Rules Matrix that cross-checks extracted tax deductions against statutory schedules, automatically flagging under-withholding or improper tax exemptions.

### 7.3. Module H: Working Capital & Adjusting Journal Entry (AJE) Working Paper Engine
* **The Problem:** Raw trial balances or bank-derived accounts are strictly unadjusted. Year-end statutory compilation requires adjusting journal entries (accruals, prepayments, depreciation schedules).
* **The Requirement:** A 12-column Working Trial Balance engine (`Unadjusted TB` $\rightarrow$ `Audit Adjustments Dr/Cr` $\rightarrow$ `Adjusted TB` $\rightarrow$ `P&L` $\rightarrow$ `Balance Sheet`) modeled as a Directed Acyclic Graph (DAG) that propagates adjustments dynamically.

### 7.4. Module I: Pre-Flight Health Gatekeeper & Materiality Thresholds
* **The Problem:** Compiling statements or running reconciliations on corrupted files (`#REF!` cells, mismatched debits and credits exceeding millions) wastes compute and produces invalid deliverables.
* **The Requirement:** An automated pre-flight health gate that calculates materiality thresholds (e.g., benchmark: $>0.5\%$ of gross revenue or PKR 500,000) and halts execution with diagnostic actionable errors if non-recoverable corruption is detected.

---

## 8. Strategic Questions & Architectural Decisions for the User

To fine-tune implementation priorities, please confirm or clarify the following four architectural decisions:

1. **Transaction Counterpart Learning & Mapping History:**
   - When converting raw bank statements (`AccountStatement sample.pdf`) to a full Trial Balance, should the counterpart categorization learn from historical client ledger mappings per organization (persisting vendor/description rules in PostgreSQL), or should it rely strictly on pre-configured statutory dictionary defaults?
2. **Reverse Financial Statement Granularity:**
   - In the reverse module ($FS \rightarrow TB$), if disclosure notes only break down expenses to the schedule level (e.g., Note 12: Administrative Expenses = PKR 5,000,000), do you want the system to output the **Schedule Grouped Trial Balance** (100% mathematically exact to the published audit), or do you want the **Synthetic Sub-Account Generator** to synthesize hypothetical client sub-accounts (e.g., Rent, Salaries, Electricity) based on industry averages?
3. **Execution Environment for VLM / Digitizer:**
   - For edge execution, do you intend to run the quantized vision model (`MonkeyOCRv2` / `OvisOCR2`) on local Nvidia GPUs (RTX 3050 / 3070 with CUDA), or should the primary production path default to CPU-accelerated vector PDF parsers (`pdfplumber` / PyMuPDF) with VLM reserved solely as a fallback for scanned raster documents?
4. **Interactive Grid Library Integration:**
   - For the in-app Excel environment, we recommend **Univer Core** due to its native multi-sheet tabs, canvas performance, and Excel formula engine. Are you aligned with Univer, or does your team have a specific preference for Handsontable or AG Grid?

---

## 9. Implementation Roadmap & Phased Delivery

```mermaid
gantt
    title LedgerIQ Expansion Implementation Roadmap
    dateFormat  YYYY-MM-DD
    section Phase 1: Core Ingestion
    Continuous Running Balance Solver      :p1_1, 2026-11-01, 10d
    Multi-Page Statement Ingestion (48p)  :p1_2, after p1_1, 8d
    Closed-Loop Disambiguation Engine      :p1_3, after p1_2, 7d
    section Phase 2: Spreadsheet & Synthesizer
    Univer Interactive Grid Integration    :p2_1, 2026-11-15, 12d
    Bank-to-TB Double-Entry Synthesizer   :p2_2, after p2_1, 10d
    Clipboard Excel Bridge (Copy/Paste)   :p2_3, after p2_1, 5d
    section Phase 3: Reconciliation & Reverse
    PO & Invoice Bipartite Matcher (MILP)  :p3_1, 2026-12-01, 12d
    Bank Disbursement Settlement Matcher   :p3_2, after p3_1, 8d
    Reverse FS De-compiler (Notes Driven)  :p3_3, 2026-12-10, 14d
    section Phase 4: Audit Pack & Polish
    Unified 3-Pane Desktop Workspace      :p4_1, 2026-12-20, 10d
    OpenXML 7-Tab Pack Formula Audit       :p4_2, after p4_1, 7d
    End-to-End Benchmark Validation       :p4_3, after p4_2, 7d
```

---
*End of Product Requirements Document. Authored for LedgerIQ Studio Engineering.*

