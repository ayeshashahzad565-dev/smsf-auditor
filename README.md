# SMSF Audit Assistant

An AI-assisted audit tool for **ASIC-registered approved SMSF auditors**. It reads a
fund's financial records, reconciles them, tests them against the SIS legislation,
flags anomalies and evidence gaps, and drafts evidence-linked working papers and
reports for the auditor to review.

> **This software never forms an audit opinion.** Its regulatory tests are deterministic
> code. AI only reads documents and explains findings. Every result is labelled
> *exception*, *insufficient evidence*, *no exception identified* or *not applicable*;
> none says "compliant". Reports are watermarked `DRAFT - NOT AN AUDIT OPINION` until the
> approved auditor records their own Part A and Part B opinions, with their SAN.

![Dashboard](docs/dashboard.jpg)

## Quick start

```bash
pip install -r requirements-dev.txt
```

```bash
uvicorn smsf_auditor.api.main:app --reload
```

In a second terminal, start the web UI (Node.js 20 or later):

```bash
cd web && npm install && npm run dev
```

Open <http://localhost:3000> and click **Load synthetic demo**. This generates a
fictional fund's documents as PDFs (bank statement, financial statements, holding
statement, investment schedule, valuation, strategy, minutes, invoices), runs them
through the real extraction pipeline, and runs every test. API docs are at
<http://localhost:8000/docs>.

The original Streamlit prototype UI still works (`streamlit run ui/app.py`, port 8501)
while the Next.js UI is confirmed on the Mac; it will then be retired.

With Docker (PostgreSQL, API and the Streamlit prototype UI):

```bash
docker compose up --build
```

Run the tests:

```bash
python -m pytest -q
```

No API key is needed. With `LLM_PROVIDER=offline` (the default), findings are explained
from templates. Set `LLM_PROVIDER=ollama` to use a local model (see `.env.example`).

### On an Apple Silicon Mac (local AI, on demand)

The Mac runs everything only while you use it: Postgres, a local
[Ollama](https://github.com/ollama/ollama) model, the API and the UI. Full steps are in
[docs/MAC_SETUP.md](docs/MAC_SETUP.md).

```bash
scripts/mac/setup.sh
```

```bash
scripts/mac/start.sh
```

```bash
scripts/mac/stop.sh
```

`stop.sh` backs up the database and documents before shutting down.

## What it does: the six modules

| Module | What it does | Where |
|---|---|---|
| **Document intelligence** | PyMuPDF text extraction, Tesseract OCR for scans, CSV bank exports. Rebuilds table rows from word positions. Keyword classification (LLM fallback when unsure). Deterministic parsers for 9 document types (LLM fallback for layouts they don't recognise, flagged for checking). SHA-256 per file. | `smsf_auditor/documents/` |
| **Financial audit (Part A)** | Bank arithmetic and running-balance breaks, statement period coverage, cash and investment reconciliations, balance sheet and operating statement integrity, member roll-forwards, contributions, benefits and rent against bank. Differences are graded against performance materiality (ASA 320). | `smsf_auditor/financial/` |
| **Compliance engine (Part B)** | 20 rules over SISA s17A, 35B, 35C, 62, 65, 66, 67/67A, 82-85, 103, 104A, 109, 126K and SISR 1.06(9A), 4.09, 4.09A, 6.17, 7.04, 8.02B, 13.14, 13.18AA. Thresholds are kept per financial year in one file. | `smsf_auditor/compliance/` |
| **Anomaly detection** | Robust z-score outliers, duplicate payments, round-sum transfers, year-end cut-off, related-party receipts, expenses without invoices, missing documents, expense ratio. All are explainable rules, not black-box models. | `smsf_auditor/anomaly/` |
| **Working papers** | ASA 230-style papers: objective, automated procedures, results linked to file and page, blank auditor conclusion and review lines. Index runs A (planning), B (Part A), C (one per Part B provision), D (analytics), E (findings, ACR screening). | `smsf_auditor/workpapers/` |
| **Reporting** | Draft audit report (Part A / Part B structure of the approved form), draft ACR with screening criteria, management letter, working-paper pack. All are ReportLab PDFs. | `smsf_auditor/reporting/` |

Around them:
* **Findings workflow**: each exception or evidence gap becomes a finding with evidence,
  citations, suggested procedures and an explanation. The auditor confirms, dismisses
  or marks it rectified, with notes. Re-running the tests keeps those reviews (findings
  are keyed by rule and item).
* **ACR screening**: a configurable screen of Part B exceptions against ACR-style
  criteria ($30k, 5% of assets, new fund, s65, unrectified). It suggests; the auditor decides.
* **Sign-off gate**: blocked until independence is confirmed, tests are current, every
  high-severity finding is reviewed and the extracted figures are confirmed. After
  sign-off the engagement is locked.
* **Audit trail**: every upload, test run, correction, review and report, with actor and time.

### Your example, end to end

The demo fund reports an investment property at **$750,000**. The system:

1. **Extracts** $750,000 from the financial statements and the investment schedule (page-referenced).
2. **Looks for valuation evidence**: it links the uploaded valuation report to the property by address.
3. **Compares** it: the valuation is $610,000, dated 12 May 2022 (50 months before year end).
   The reported value is a trustee estimate for an asset that is 55% of the fund, and it is up 23% on the prior year.
4. **Raises a finding** under SISR reg 8.02B as *insufficient evidence*, citing reg 8.02B and the ATO valuation guidelines,
   with the evidence (schedule, FS page, valuation page) and a suggested procedure (obtain a current independent valuation).
5. **Leaves the conclusion to the auditor**, who reviews it in Findings Review.

The demo plants ten more issues (loan to the members' son, in-house assets over 5%,
personal expenses, a minimum pension shortfall, a $1,250 cash difference, uninsured
artwork at the members' home, a duplicate fee, a stale strategy, a missing trustee
declaration, a year-end purchase). The test suite asserts all 11 are found and that
clean items produce no false positives.

## How the AI is used, and where it is not

| Layer | Used for | Never used for |
|---|---|---|
| **Python (deterministic)** | All calculations, reconciliations, thresholds, rule outcomes, severity, ACR screening | — |
| **LLM** (local Ollama model; Gemini / Groq for synthetic funds only; offline) | Classifying ambiguous documents; extracting fields from layouts the parsers don't know; explaining findings in plain English | Deciding outcomes, severity or opinions |
| **RAG** | Attaching the provision a rule tested, plus the ATO guidance linked to it; free-text search | Deciding what the law is (the auditor reads the source) |

Guardrails:
* The system prompt forbids conclusions. A post-filter (`ai/guardrails.py`) removes any
  sentence that reads as an opinion ("the fund is compliant", "unqualified opinion", ...).
* LLM-extracted documents are marked `parse_method=llm` and the UI asks for figures to be checked.
* Funds are tagged `synthetic` or `client`. **Client document text only ever reaches a
  local model**: Ollama at a loopback, private or Tailscale address. Cloud providers are
  replaced by the offline templates for client funds, whatever the configuration says.
* Firm rules for the AI, reviewed by the registered SMSF auditor, live in
  `knowledge/firm/approved_rules.md`. They are added to every AI prompt once its
  `status` is `approved`; `GET /health` shows the version in use. The code guardrails
  above still apply, because a model can ignore a prompt.
* Explanations are generated once per finding and kept until the finding changes. With
  `EXPLAIN_ON_RUN=false`, a run uses templates and the model explains a finding when the
  auditor asks (`POST /findings/{id}/explain`, or **Explain with AI** in the UI).
* Citations are deterministic: the tested provision, plus guidance explicitly linked to it
  (`related:` in `knowledge/*.md`). Keyword search is used only when no provision matches.
  This is because keyword search over a finding's wording surfaced plausible-looking but
  irrelevant passages.

## Technology stack, and what I'd change

The stack you proposed works, and this build uses most of it. My recommendations:

| Area | Proposed | Used here | Recommendation |
|---|---|---|---|
| Backend | FastAPI | FastAPI | Keep. |
| Frontend | Streamlit | **Next.js** (Streamlit kept as the prototype) | Moved to Next.js for fast page loads and fine-grained state. It talks only to the FastAPI service, through a typed client generated from the API schema. See [web/README.md](web/README.md). |
| Database | PostgreSQL | PostgreSQL (SQLite for local dev) | Keep. Add **Alembic** migrations before real data (the MVP uses `create_all`). |
| AI | Gemini / Groq | Both, via plain HTTPS, plus offline mode | **Free tiers are for synthetic data only.** Google's free Gemini tier may use content to improve its products. For client data use a paid/enterprise tier with no training on inputs and Australian data residency where possible (e.g. Vertex AI in `australia-southeast1`), and assess cross-border disclosure under APP 8 of the Privacy Act 1988. Groq processes in the US. |
| Extraction | PyMuPDF + OCR | PyMuPDF + Tesseract (via PyMuPDF) | Fine for typed PDFs. For scanned tables at volume, consider **AWS Textract or Google Document AI** (both available in Sydney regions). |
| Calculations | Pandas | Pandas | Keep. Amounts are `NUMERIC(14,2)` in the database. |
| RAG | ChromaDB | **BM25 by default**, ChromaDB optional (`RAG_BACKEND=chroma`) | Legal retrieval depends on exact tokens ("s66", "13.18AA") that keyword ranking handles well, and the corpus is small. For vectors, consider **pgvector** in the same PostgreSQL: one fewer service, and backups and access control are shared with audit data. |
| Reporting | ReportLab | ReportLab | Keep. |
| Deployment | Docker | Dockerfile + compose (Postgres, API, UI) | Add a reverse proxy with TLS, OIDC auth, encrypted storage for uploads, and backups. |

## Regulatory design

* **Part A / Part B separation**: financial tests (`part="A"`) and SIS compliance tests
  (`part="B"`) are separate, mirroring the approved form (NAT 11466). The draft report
  shows every Part B provision with its automated result, and "Not tested by automation"
  where the auditor must perform procedures (e.g. s105, s104, reg 13.12).
* **Standards referenced**: ASAE 3100 (Part B), ASAE 3000, GS 009, ASA 230
  (documentation), ASA 320 (materiality), ASA 500/580 (evidence, representations),
  ASA 520 (analytics), APES 110 (independence).
* **Independence**: recorded per engagement, and required before sign-off.
* **Thresholds** (caps, transfer balance cap, pension factors, 5% in-house limit, ACR
  screening) are in `smsf_auditor/compliance/reference.py`, keyed by financial year.
  **Verify them against current ATO rates before use.** FY2025 and FY2026 are configured;
  later years fall back to the latest configured year with a warning.
* See [`docs/REGULATORY.md`](docs/REGULATORY.md) for the provision-to-test map.

The knowledge base (`knowledge/`) holds **plain-English summaries written for retrieval,
not the law**. Upload authoritative text (legislation compilations, ATO guidance,
GS 009) through the Knowledge Base page or `POST /knowledge/documents`.

## Before using real client data

This is an MVP built and tested on synthetic data. Before any real records:

- [ ] Authentication (OIDC/SSO) and role-based access. Today the `X-User` header only *names* the actor.
- [ ] Encryption at rest for uploads and database; TLS everywhere.
- [ ] A privacy impact assessment (Privacy Act 1988, APPs); data retention matching s35AE/s103 periods.
- [x] Local-only AI for client data (Ollama on the Mac).
- [ ] Alembic migrations, backups, monitoring.
- [ ] A qualified SMSF auditor to review every rule and threshold against current law and GS 009.
- [ ] Testing on real document layouts. The deterministic parsers are tuned to common layouts; real bank and broker statements vary widely.

## Project layout

```
smsf_auditor/
  api/            FastAPI app and schemas
  documents/      extract.py (PDF/OCR/CSV), classify.py, parsers.py, ingest.py
  financial/      categorise.py (transactions, related parties), reconcile.py (Part A)
  compliance/     reference.py (thresholds), rules.py (Part B), acr.py (screening)
  anomaly/        detect.py
  findings/       engine.py (run tests, findings, citations, explanations), summary.py
  ai/             llm.py (Ollama/Gemini/Groq/offline), tasks.py, guardrails.py (+ approved firm rules)
  rag/            knowledge.py (BM25 + optional Chroma)
  workpapers/     generator.py
  reporting/      pdf.py
  synthetic/      generator.py (fictional fund + PDFs with planted issues)
knowledge/        retrieval summaries of SISA, SISR, standards, ATO guidance
  firm/           approved_rules.md: the auditor-reviewed rules added to AI prompts
scripts/mac/      setup, start, stop, backup, restore for an Apple Silicon Mac
scripts/          benchmark_llm.py: compare local models on the synthetic fund
web/              Next.js UI (App Router, TanStack Query, typed API client)
ui/               Streamlit prototype UI (to be retired)
tests/            47 tests, including end-to-end, fake-LLM and local-only paths
```

## Suggested next phases

1. **Pilot on real layouts**: collect anonymised statements from the main banks and
   platforms, add parsers or LLM extraction prompts, and measure extraction accuracy.
2. **Prior-year roll-forward**: carry balances, assets and unrectified contraventions
   from last year's engagement automatically.
3. **More Part B coverage**: LRBA structure checks (s67A/67B), s105 member reports,
   reg 13.12, related-party detection from ASIC/ABN lookups.
4. **External confirmations**: bank and registry data feeds (e.g. via the fund's
   administration platform) instead of PDFs.
5. **Logins and roles** in the Next.js UI before any client data (roadmap Phase 4).
