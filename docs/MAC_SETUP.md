# Running the SMSF Auditor on an Apple Silicon Mac

This sets the app up on a MacBook Pro (M1, 16 GB) that runs it only while you use it.
Everything, including the AI model, runs on the Mac: no client data goes to a cloud
service.

## What you need

* An Apple Silicon Mac (M1 or later), macOS up to date, about 20 GB free disk.
* [Homebrew](https://brew.sh).
* FileVault turned on (System Settings > Privacy & Security > FileVault) before any
  client data goes in.

## One-time setup

From the project folder:

```bash
scripts/mac/setup.sh
```

It installs Postgres 16, Ollama, Python 3.12, Node.js and Tesseract with Homebrew, creates
the `smsf_auditor` database and the `.venv` Python environment, writes `.env` for the Mac,
downloads the AI model (`gemma4:e4b-it-qat`, about 6 GB, first time only) and builds the
web UI. Then it stops everything again.

## Each session

```bash
scripts/mac/start.sh
```

This starts Postgres and Ollama, loads the model into memory, starts the API and the UI,
prints a health check (which model reads client data, the firm AI rules version, free
disk space, the last backup) and opens <http://localhost:3000>. The first explanation of a
session is a few seconds slower while the model loads.

After a `git pull`, `start.sh` rebuilds the web UI by itself (about a minute) if its code
changed. To use the original Streamlit UI instead, run `UI=streamlit scripts/mac/start.sh`
(it opens on port 8501).

```bash
scripts/mac/stop.sh
```

This backs up the database and uploaded documents, then stops everything and frees the
Mac's memory. Use `scripts/mac/stop.sh --no-backup` to skip the backup.

## Backups and restore

Backups go to `~/SMSF-Auditor-Backups` unless you set `BACKUP_DIR`. A backup on the
Mac's own disk does not survive the disk failing or the Mac being lost: point it at an
encrypted external drive (format it as APFS, encrypted, in Disk Utility):

```bash
BACKUP_DIR="/Volumes/SMSF Backup" scripts/mac/stop.sh
```

The newest 30 database dumps are kept. To restore (replaces the current data):

```bash
scripts/mac/restore.sh
```

Test a restore once before relying on the backups (roadmap Phase 4).

## Choosing the model

The default `gemma4:e4b-it-qat` is about 6 GB, which leaves room on a 16 GB Mac for
Postgres, the API and the UI. To compare models on the synthetic demo fund (nothing is
written to your database):

```bash
ollama pull gemma4:e2b
```

```bash
.venv/bin/python scripts/benchmark_llm.py gemma4:e4b-it-qat gemma4:e2b
```

Results print as a table and are saved in `benchmarks/`. To switch, set `OLLAMA_MODEL` in
`.env` and restart. Models of 9 GB or more (for example the default `gemma4:e4b` tag)
leave the Mac short of memory when everything else is running.

## Settings worth knowing

| Setting in `.env` | Default | What it does |
|---|---|---|
| `LLM_PROVIDER` | `ollama` (after setup) | `offline` turns AI off; templates explain findings. |
| `OLLAMA_MODEL` | `gemma4:e4b-it-qat` | The local model. |
| `EXPLAIN_ON_RUN` | `true` | `false`: runs are faster; click **Explain with AI** on a finding when you want one. |
| `LLM_CONCURRENCY` | `2` | Explanations requested at once. |
| `OLLAMA_KEEP_ALIVE` | `30m` | How long the model stays in memory after the last request. |

## A second user

The app listens only on the Mac itself. For a second person to use it from their own
laptop, both machines join a private network (for example Tailscale) and you start the
app with `BIND=0.0.0.0 scripts/mac/start.sh`. This opens the web UI only: the API always
stays on the Mac, and the UI passes requests to it. Do this only once logins are in place
(roadmap Phase 4): until then anyone who can reach the Mac's port can use the app.

## Firm rules for the AI

`knowledge/firm/approved_rules.md` holds the rules the registered SMSF auditor approves
for the AI. It ships as a draft and is not given to the model until its `status` line
says `approved`. After the review, also fill in `version`, `reviewed_by` and
`reviewed_on`. The start-up health check shows which version is in use.
