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
