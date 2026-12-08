# LedgerIQ — Autonomous Statutory Accounting, OCR Digitization & Audit Analytics Platform

[![Backend CI](https://github.com/abdulhaseeb-786/FYP-LedgerIQ/actions/workflows/backend-ci.yml/badge.svg)](https://github.com/abdulhaseeb-786/FYP-LedgerIQ/actions/workflows/backend-ci.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)
![FastAPI](https://img.shields.io/badge/FastAPI-0.111+-009688.svg)
![Next.js](https://img.shields.io/badge/Next.js-14-black.svg)

**LedgerIQ** is a service-ready modular monolith for corporate accounting, statutory financial statement compilation (Companies Act 2017 Fifth Schedule & IFRS for SMEs), neuro-symbolic document digitization, and automated audit analytics.

---

## Core Modules

1. **Module 3 — Autonomous Statutory Statement & Dynamic Notes Compiler (`src/fyp_module3/`)**
   - Ingests 3-to-4 column Trial Balance Excel workbooks (balanced or unbalanced).
   - **Intelligent Parity Balancer:** Resolves inverted polarity and transposition/slide errors (`Δ mod 9 == 0`) with automatic rollback if variance does not strictly decrease.
   - **Dynamic Statutory Notes & Live OpenXML Formulas:** Synthesizes linked Notes 4–12, P&L, SOFP, Changes in Equity, and Cash Flows driven by live `='TB'!` and `=SUMIF(...)` formulas.
   - **Post-Export Workbook Audit:** Re-reads and evaluates exported `.xlsx` formulas to verify `A = L + E` and zero note leakage.

2. **Module 7 — Edge OCR & Document Digitizer (`backend/app/modules/document_digitizer/`)**
   - Image preprocessing, deskewing, and patch slicing (`preprocessor.py`).
   - Spatial grid extraction and closed-loop symbolic verification (`spatial_grid.py`, `symbolic_verifier.py`).

3. **Module 8 — Audit Analytics Engine (`backend/app/modules/audit_analytics/`)**
   - General Ledger parsing (`gl_parser.py`).
   - Benford's Law digit analysis (`benford.py`), Isolation Forest anomaly detection (`isolation_forest.py`), and ISA 520 financial ratios (`ratios.py`).

---

## Architecture

```text
├── backend/                  # FastAPI modular monolith (Users, Projects, Statements, Digitizer, Audit)
│   ├── alembic/              # Database migrations
│   ├── app/
│   │   ├── core/             # Config, async SQLAlchemy, JWT security, logging
│   │   └── modules/          # Vertical domain slices
│   └── tests/                # Backend API integration tests
├── src/fyp_module3/          # Core statutory statement compiler & CLI
├── frontend/                 # Next.js 14 frontend & test workbench
├── deploy/                   # Dockerfiles, Docker Compose (dev/prod), Nginx config
├── docs/                     # Architecture, deployment, and expansion PRDs
└── tests/                    # 161 unit, corpus, digitizer, and audit analytics tests
```

---

## Quick Start

### 1. Local Python Environment

```bash
python -m venv venv
# Windows
venv\Scripts\activate
# macOS / Linux
source venv/bin/activate

pip install -r backend/requirements.txt
pip install -r backend/requirements-dev.txt
pip install -e .
```

### 2. Run Automated Tests

```bash
# Backend API & module tests
python -m pytest backend -v

# Core compiler, digitizer & audit analytics suite
python -m pytest tests -v
```

### 3. Run via Docker Compose

```bash
cd deploy/compose
cp ../../backend/.env.example .env
docker compose up --build
```

- **API Docs (Swagger UI):** `http://localhost:8000/docs`
- **Health Check:** `http://localhost:8000/api/v1/health`

### 4. Run Statutory Compiler CLI

```bash
python -m fyp_module3.cli --input path/to/TB.xlsx --output Financial_Statements.xlsx \
    --entity "Aimal Khan Traders" --period "June 30, 2025"
```

| Flag | Effect |
| --- | --- |
| `--sheet` | Parse a named worksheet instead of auto-detecting |
| `--no-health-gate` | Compile despite critical pre-flight defects, for diagnosis |
| `--allow-working-capital-plug` | Permit an unsupported balancing entry (`RECOVERED_WARNING`) |

---

## Documentation

- [System Architecture](docs/architecture.md)
- [Deployment Guide](docs/deployment.md)
- [Expansion Modules PRD](docs/PRD_LEDGERIQ_EXPANSION_MODULES.md)
