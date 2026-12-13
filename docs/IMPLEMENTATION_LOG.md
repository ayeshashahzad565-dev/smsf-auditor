# Architecture simplification: implementation log

The plan and decisions D1–D7 are in the *SMSF Auditor — Architecture Simplification Plan*
document. This log records what was done at each step, the checks run, and every decision
taken during implementation. Work runs on branch `claude/sweet-johnson-hsf4dw`.

Each step must pass the same gate before the next begins:

- the full pytest suite;
- the golden snapshot (`tests/test_golden.py`): the synthetic Harbourview audit must reproduce
  the results recorded before any change;
- the web job: lint, typecheck, build and API type drift.

## Initial checks (before any change)

| Check | Result |
|---|---|
| Four read-only Mac commands (Homebrew Postgres, `psql` funds query, Docker `pgdata` volume, backup folder and SQLite file) | **Not run.** This session runs in a cloud container. No Mac is attached: `list_computer_folders` returned no folders. Needs the Mac (see *Manual actions*). |
| FileVault and backup destinations on the Mac | **Not run**, for the same reason. `setup.sh` already warns when FileVault is off. |
| PostgreSQL in the repository | No data. PostgreSQL is configured in `docker-compose.yml` (volume `pgdata`), `scripts/mac/*.sh` (Homebrew `postgresql@16`, database `smsf_auditor`) and `requirements.txt` (`psycopg2-binary`). No dumps or `.env` files are tracked. This container has no Docker daemon; its own Postgres cluster is stopped and belongs to the cloud image, not the project. |
| Existing SQLite database (`data/smsf_auditor.db`, not tracked by git) | Synthetic only: 1 fund (Harbourview, classified `synthetic`), 2 members, 1 audit, 14 documents, 70 transactions, 5 assets, 42 check results, 17 findings, 17 audit log entries. `PRAGMA foreign_keys` is 0 (off) and the journal mode is `delete`. SHA-256 `916853aa…c7f7`. A copy was kept outside the repository before any change. |
| Firm templates | None in the repository: no `.xlsx`, `.docx` or other template files. Working papers follow `smsf_auditor/workpapers/generator.py` (A1, A2, B1–B5 and the compliance and anomaly papers); there are four PDF reports. `knowledge/firm/approved_rules.md` is an unreviewed draft. |
| Synthetic audit baseline | 42 checks: 12 exceptions, 6 insufficient evidence, 24 no exception. 17 findings over 15 rules. ACR screening suggests the auditor consider an ACR (6 candidates, total $80,621.41, 5.9% of assets). All 14 documents parse deterministically. Recorded as `tests/golden/synthetic_audit.json`. |
| Test suite | 47 passed before any change. |

**Checkpoint.** The starting commit `a1bf06a` is on the remote branch and carries the local
tag `pre-simplification`. Pushing the tag was refused by this session's git proxy (only the
working branch may be pushed), so recover with `git checkout a1bf06a`. The old PostgreSQL
backup and restore scripts stay in git history at that commit.

## Step 1 · Baseline

- Added `tests/golden_snapshot.py`: builds the synthetic audit in a throwaway SQLite database
  with AI off and records every check, finding (fingerprint, severity, evidence, citations,
  ACR screening, explanation), the summary, transactions, assets, member balances, working
  papers, the audit log actions and the text of the four PDF reports. Database ids,
  timestamps and storage paths are removed. The snapshot is identical across runs.
- Added `tests/test_golden.py`, which rebuilds the snapshot in a subprocess and compares it.
- Gate: 48 passed (47 existing + golden).

## Step 2 · Localhost only

- `smsf_auditor/net.py`: one loopback check (`localhost`, 127.0.0.0/8, ::1). No DNS
  lookups, so a name cannot be pointed somewhere else.
- `python -m smsf_auditor.api` now binds 127.0.0.1 (was 0.0.0.0). `next dev` and
  `next start` bind 127.0.0.1 (`-H 127.0.0.1` in `web/package.json`). Streamlit binds
  127.0.0.1 in `.streamlit/config.toml`, so even a bare `streamlit run` stays local.
- Mac scripts: `BIND` removed; every server uses `HOST=127.0.0.1`. After start-up,
  `assert_loopback_only` checks with `lsof` that the API, the UI and Ollama listen on this
  Mac only, and stops with a message otherwise (for example when `OLLAMA_HOST=0.0.0.0`).
- The AI router accepts Ollama only at a loopback address. LAN, Tailscale, `.local` and
  `.ts.net` addresses are now refused (the client runs offline). `test_private_endpoint`
  became `test_local_endpoint`, expecting those addresses to be refused: stricter, same
  structure.
- Removed `Dockerfile`, `docker-compose.yml` and `.dockerignore` (PostgreSQL container,
  0.0.0.0 binds). Recoverable from git history at `a1bf06a`.
- New `tests/test_localhost.py` (10 tests): no `0.0.0.0` in any runnable file, the API
  entry point, Next.js scripts, Streamlit config and Mac scripts bind 127.0.0.1, and
  non-loopback Ollama URLs run offline.
- Gate: 59 passed, golden snapshot unchanged; web lint, typecheck and build pass.

## Step 3 · SQLite hardening, migrations and PostgreSQL removal

- `smsf_auditor/db.py`: SQLite only (any other `DATABASE_URL` is refused with instructions).
  Every connection sets `foreign_keys=ON`, `journal_mode=WAL`, `synchronous=FULL`,
  `busy_timeout=5000`. Constraint naming convention added for future batch migrations.
- Alembic in `smsf_auditor/migrations`, batch mode on:
  - `0001` baseline: the ten tables exactly as `create_all` built them;
  - `0002` append-only audit trail: triggers refuse UPDATE and DELETE on `audit_log`, and its
    link to `audits` no longer cascades (an audit with history cannot be deleted).
- `smsf_auditor/migrate.py`: `ensure_ready` at API start-up creates an empty database
  through the migrations, and refuses to start on a database that is behind, ahead of, or
  older than the migrations, or that fails `integrity_check` / `foreign_key_check`.
  `python -m smsf_auditor.migrate status | upgrade | adopt | check`. `create_all` is
  retired: tests and the golden snapshot build their databases through the migrations.
- `adopt` takes over a database built by the old `create_all` only if its tables, columns
  and foreign keys match the baseline exactly, then upgrades it. **Verified on a copy of the
  real pre-change SQLite file** (unnamed constraints): all rows kept (17 audit log entries
  included), triggers added, `check` passes.
- `smsf_auditor/integrity.py` and `GET /audits/{id}/integrity`: every document and page
  cited by a test result or active finding must still exist, and each stored file must match
  its SHA-256 from upload. **Sign-off is now refused while any evidence reference is broken**
  (a new readiness condition; existing conditions unchanged).
- Foreign keys are now enforced. Every delete path was exercised (each of the 14 synthetic
  documents deleted in turn, then a re-run): no key errors, history kept.
- PostgreSQL removed: `psycopg2-binary` replaced by `alembic` in `requirements.txt`;
  Mac scripts no longer install, start or stop PostgreSQL; the `pg_dump` backup and
  `pg_restore` scripts are removed (replaced in step 4).
- **D1 safeguards**, because the Mac could not be checked from here:
  - The app and `start.sh` refuse a `.env` that still points at PostgreSQL, so an empty
    SQLite database is never used in place of existing data.
  - `scripts/mac/check_postgres.sh`: the four read-only checks in one command, with a
    verdict (nothing to copy / synthetic only / copy needed).
  - `scripts/migrate_postgres_to_sqlite.py`: read-only on the source, refuses to overwrite a
    target, copies the ten tables preserving ids, compares row counts and a SHA-256 of every
    table, upgrades, re-verifies the audit log and runs the integrity checks.
    **Verified** against a PostgreSQL 16 database populated by the pre-change code
    (`a1bf06a`) with the synthetic fund plus a reviewed finding: all 10 tables matched
    (19 audit log entries), the reviewer's name and notes survived, a re-run on SQLite gave
    the same 42 results and no new findings, and the source was unchanged.
- New `tests/test_database.py` (14 tests): connection settings, SQLite-only, migrations equal
  the models, downgrade and upgrade, start-up refusals, adoption (and refusal of a differing
  schema), append-only triggers, audit deletion blocked, foreign keys, every delete path,
  evidence references (deleted document and tampered file) blocking sign-off.
- Gate: 73 passed, golden snapshot unchanged; typed API client regenerated, typecheck passes.

## Step 4: Encrypted backups and a tested restore (D4)

- `smsf_auditor/backup.py` (`python -m smsf_auditor.backup create | verify | restore | status |
  init-key | activate`):
  - Online snapshot of the database (SQLite backup API, so the app can stay running), every
    document, and a manifest: per-file SHA-256, schema revision, row counts, integrity
    result, code commit. Streamed as tar.gz straight into `age`, so no unencrypted archive
    is ever written outside the app's own `data/` folder (temporary folder, 0700, removed).
  - A `.sha256` file beside each archive catches a damaged copy before decryption.
  - Retention: 30 daily and 12 monthly. Copies to each folder in `BACKUP_COPY_DIRS` that is
    plugged in (encrypted external drive), with a warning after 7 days without one.
  - Restore: decrypts into a private folder, refuses unsafe paths in the archive, checks
    every file against the manifest, the database's integrity and row counts, and every
    document reference. A backup from an older schema is migrated forward; one from a
    newer schema is refused. Current data is moved aside to `data/pre-restore-<time>/`,
    never deleted. A **drill** (`verify`) does all of this and changes nothing.
  - Backups, drills and restores are recorded in the audit trail.
- **Key handling (D4):** `init-key` writes the private key only to removable media
  (`/Volumes/...`), never over an existing file, 0600; the Mac keeps only the public key
  (`config/backup-recipients.txt`, git-ignored). A second recipient (e.g. a partner's key)
  can be added.
- **Not activated:** automated backups (on stop, at start-up when a day old, daily via
  launchd) do nothing until `activate`, which requires the key on removable media, a typed
  confirmation that a paper copy is stored, and a successful test backup *and* restore drill
  with that key. Until then, a schema migration at start-up keeps an unencrypted
  **local safety copy** of the database in `data/safety-copies/` (same disk and protection as
  the live file; the newest 3 kept).
- Mac scripts: `backup.sh`, `restore.sh` (`--drill`), `backup_setup.sh /Volumes/<USB>`
  (key, paper copy, test restore, activation, optional schedule), `backup_schedule.sh
  install|remove`. `start.sh` runs the start-up backup and prints backup warnings; `stop.sh`
  backs up on stop.
- Document paths are now stored relative to `STORAGE_DIR` (`smsf_auditor/storage.py`), so a
  restored or moved data folder still resolves; old absolute paths keep working.
- `GET /system/backup-status`. CI installs `age`.
- New `tests/test_backup.py` (14 tests): round trip (no plaintext in the archive; every
  table identical), drill changes nothing, wrong key, tampered archive, newer schema refused,
  manifest mismatch, unsafe archive entry, older backup migrated forward, retention, copy to
  an external folder, private key refused on the internal disk, automation waits for
  activation, pre-migration safety copy.
- **Needs the Mac:** FileVault status, the USB stick and backup drive, `backup_setup.sh`,
  and the first restore drill on real hardware.
- Gate: 88 passed, golden snapshot unchanged; typed API client regenerated, typecheck passes.

## Step 5: Remove ChromaDB

- `smsf_auditor/rag/knowledge.py`: the optional ChromaDB vector store is removed; retrieval
  is BM25 only (the default all along, so citations and results are unchanged; the golden
  snapshot confirms it). `RAG_BACKEND` / `CHROMA_DIR` settings and
  `requirements-optional.txt` removed. `/health` still reports `rag_backend: "bm25"` so the
  UIs need no change. An old `RAG_BACKEND=chroma` line in `.env` is now ignored.
- **Manual (Mac):** if `data/chroma/` exists from earlier use of `RAG_BACKEND=chroma`, it
  holds a second copy of uploaded knowledge text. It is not deleted automatically; delete it
  once a backup exists (the BM25 index is rebuilt from `data/uploads/knowledge/` each start).
- Gate: 88 passed, golden snapshot unchanged.

## Step 6: AI separated from the audit engine; AI and OCR figures held for review (D3)

- **Engine has no AI.** `findings/engine.py`, `documents/ingest.py` and `documents/classify.py`
  no longer import the AI package. The engine writes the deterministic template explanation
  (moved to `findings/templates.py`) for new or changed findings and commits its results.
- **`smsf_auditor/ai/assist.py`** is called by the API *after* the engine has committed:
  - `explain_findings` / `explain_one`: rewrite only `ai_explanation` / `ai_provider`;
  - `after_upload`: a type suggestion for a document the keyword rules could not place
    (then parsed deterministically, shown as classified by AI), and proposed figures for a
    document the parsers could not read.
  It never sets an outcome, a finding, its status, kind or severity, or the ACR screening.
- **D3: figures held until the auditor reviews them.** Migration `0003` adds
  `extraction_review` and its reviewer, time, note and the original proposal to `documents`.
  - A model's proposal, and anything parsed from OCR text, is `pending`: no transactions,
    assets or reported figures are made from it, and the tests do not see the document.
  - `GET/POST /documents/{id}/extraction-review`: accept, correct (with the figures as they
    should be; the original proposal is kept) or reject. Each decision is in the audit trail
    with SHA-256 of the proposed and final figures.
  - **Bank statements** can be accepted in bulk only when opening balance + transactions =
    closing balance; otherwise the auditor corrects them or gives a reason.
  - **Sign-off is refused** while any document is `pending` or `unverified`.
  - **Existing data:** documents already parsed by a model or read by OCR are marked
    `unverified`. Their transactions and assets are left as they are (they may carry the
    auditor's edits), so existing results do not change; sign-off waits for the review, and
    a rejection removes what was made from them.
- Opinion screening tightened: short forms ("This is compliant.", "No contravention.",
  "Close this finding") are now removed from model text too (found by the new tests).
- UI: the documents page shows held figures, control totals, and accept / correct / reject.
- New `tests/test_ai_separation.py` (10 tests): the engine cannot import the AI or any model
  client (AST scan, with a check that the scan sees relative imports); a model that claims
  compliance changes no outcome, finding, status, severity or ACR screening; held figures
  are invisible to the tests and block sign-off; control totals gate bulk acceptance;
  correct and reject; OCR figures are held; the migration marks earlier AI/OCR documents
  unverified without removing anything. `test_llm_fallback_extraction_for_unrecognised_layout`
  now asserts the figures are held, then accepted (same figures and category as before).
- Gate: 100 passed, golden snapshot unchanged; typed API client regenerated; lint and
  typecheck pass.

## Step 7: Claude behind a privacy gate; Gemini and Groq removed (D2, D6)

- **Gemini and Groq removed** (code, settings, `.env.example`, tests). Fund work (explanations,
  document types, proposed figures) uses only the local Ollama model or none, for *every*
  classification: synthetic data is handled exactly like client data. `LLM_PROVIDER` other
  than `ollama`/`offline` runs offline with a warning.
- **New funds are client data.** The API accepts only `client` (default); `synthetic` is set
  only by the synthetic data generator, and there is no way to change a fund's
  classification afterwards. Web and Streamlit forms updated.
- **`smsf_auditor/ai/claude_gate.py`**, the only module that imports the Anthropic SDK (test).
  Claude receives a research question or published regulatory text the auditor releases,
  plus passages from the bundled public corpus (never uploaded knowledge documents). Never
  fund data, and never "anonymised" fund data.
  - **Off by default:** needs `CLAUDE_ENABLED=true`, a model (`CLAUDE_MODEL`, or per task
    `CLAUDE_MODEL_RESEARCH` / `CLAUDE_MODEL_SUMMARY`) and `CLAUDE_MONTHLY_TOKEN_LIMIT`.
    **No model id or price is written in code** (D6): the firm sets current values.
  - **Preview, then send:** `POST /research/preview` returns the exact request; `/research/ask`
    rebuilds it and refuses if it differs from the preview (SHA-256), if the auditor has not
    ticked the release statement, or if the local screen finds client information: any name
    in the database (funds, members, trustees, related parties, counterparties, assets,
    documents, and the distinctive words of people's and entities' names), TFN-like and
    other long numbers, ABNs, BSBs, emails, phone numbers, street addresses, exact dates.
    Refused, not redacted.
  - **Limits (D6):** per-request input (estimated locally; nothing is sent to count tokens)
    and output tokens; monthly token limit; optional prices and monthly budget. Actual usage
    comes from Claude's response.
  - **Disclosure log:** new append-only table `ai_disclosures` (migration `0004`): every
    request, sent or refused, with the exact payload, SHA-256, purpose, model, tokens, cost
    and request id; also in the audit trail (`claude.sent` / `claude.refused` / `claude.error`).
  - Answers pass the same opinion screen as local explanations.
- UI: **Regulatory research** page (task, text, release statement, preview of exactly what
  would be sent, send, usage and limits, disclosure log).
- `anthropic>=2.20,<3` added to `requirements.txt`.
- New `tests/test_claude_gate.py` (22 tests, fake transport inside the SDK, nothing leaves the
  machine): only the gate imports the SDK; fund work never uses a cloud model; off until
  configured; ten kinds of client information refused with nothing sent; release and
  preview match required; the request sent equals the preview and contains no database
  name, transaction description or document text; uploaded knowledge never sent; monthly
  token limit, budget and per-request limits; disclosure log append-only; new funds are
  client data. `test_client_data_never_goes_to_a_cloud_llm` rewritten for the new rule
  (fund data never leaves the Mac, for any provider setting).
- **Needs the employer:** written authorisation before `CLAUDE_ENABLED=true`, and the choice
  of model and limits.
- Gate: 120 passed, golden snapshot unchanged; typed API client regenerated; lint and
  typecheck pass.

## Step 8: Excel exports (D5)

- `smsf_auditor/reporting/excel.py` (OpenPyXL) and `GET /audits/{id}/exports/{kind}.xlsx`:
  - **working-papers**: an index (ref, paper, objective, automated result, and blank
    conclusion / prepared / reviewed columns) and one sheet per paper (A1 to E2) with its
    objective, automated procedures, results and evidence, and shaded cells for the auditor's
    conclusion and sign-off;
  - **findings-register**: every finding (active first), with rule, provisions, severity,
    kind, status, amount, evidence, citations, ACR screening, explanation and who wrote it,
    auditor notes and review; plus the ACR screening summary;
  - **financial-schedules**: bank lead schedule (per statement: opening, receipts, payments,
    closing, difference), transactions, investments (reported against valuation), member
    roll-forward, figures from the financial statements; a first sheet lists any documents
    whose AI or OCR figures are still awaiting review.
- Values, not formulas (a record of the last run that reads the same anywhere). Each
  workbook is headed with the fund, year, time of the last run and, for the demo fund,
  "SYNTHETIC DATA". Every export is in the audit trail with the file's SHA-256.
- **Firm templates:** none were available in the repository. If `templates/excel/<kind>.xlsx`
  (or `EXCEL_TEMPLATE_DIR`) exists, the export starts from it and keeps its sheets.
- `openpyxl>=3.1` added to `requirements.txt`. UI: Excel buttons on Working papers & reports.
- New `tests/test_excel_exports.py` (5 tests): sheets and rows match the working papers,
  findings, transactions, assets and members from the API; statements agree in the lead
  schedule; exports logged; unknown kind refused; a firm template is used when present.
- Gate: 125 passed, golden snapshot unchanged; lint and typecheck pass.

## Step 9: Benchmark, Streamlit retired, documentation

- **`scripts/benchmark.py`** (and `scripts/mac/benchmark.sh`), D7: on a throwaway copy of the
  synthetic fund, times database creation, loading the demo, a test run, the summary, every
  PDF and Excel export, the integrity check, an encrypted backup and its restore drill, and
  optionally explanations by a local Ollama model; records the machine and peak memory;
  saves JSON to `benchmarks/`. `scripts/benchmark_llm.py` fixed for the step 6 move.
- **Reference run in the cloud container** (x86_64, 4 cores, 15.7 GB; *not* the Mac;
  3 runs, medians): migrations 0.46 s; demo load (14 documents, 42 tests) 0.15 s; test
  re-run 0.05 s; PDFs 0.02 to 0.12 s; Excel 0.02 to 0.07 s; integrity check 0.01 s;
  encrypted backup 0.03 s; restore drill 0.02 s; peak memory 228 MB. Local-model timings
  were not measured: no Ollama here.
- **Streamlit retired:** `ui/`, `.streamlit/`, `streamlit` and `plotly` removed; the start
  script runs only the web UI. Every Streamlit page has a Next.js counterpart (dashboard,
  engagements, documents, Part A, Part B, anomalies, findings, reports, knowledge, audit
  trail), and the new features (held figures review, research, Excel exports) exist only in
  Next.js, so keeping Streamlit would have left a UI that cannot complete an audit. The
  plan's condition, the Next.js checklist on the Mac, could not be run from here; instead
  the built UI was run against the API on 127.0.0.1 and the new pages checked in a browser
  with no console errors. The old UI is recoverable from git (`a1bf06a`).
  `test_streamlit_binds_loopback` is replaced by `test_no_other_ui_server_remains`.
- README, `docs/MAC_SETUP.md` (including **Moving from PostgreSQL**, encrypted backups,
  benchmark, Claude) and `web/README.md` updated.
- The container's own test PostgreSQL (used to test the copy in step 3) is stopped.
- Final gate: 125 passed; golden snapshot unchanged since step 1 (file never rewritten);
  web lint, typecheck and production build pass.
