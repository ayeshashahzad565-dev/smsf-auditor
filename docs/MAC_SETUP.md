# Running the SMSF Auditor on an Apple Silicon Mac

This sets the app up on a MacBook Pro (M1, 16 GB) that runs it only while you use it.
Everything, including the AI model for fund data, runs on the Mac and listens on
127.0.0.1 only: no fund data goes to a cloud service.

## What you need

* An Apple Silicon Mac (M1 or later), macOS up to date, about 20 GB free disk.
* [Homebrew](https://brew.sh).
* FileVault turned on (System Settings > Privacy & Security > FileVault) before any
  client data goes in. `setup.sh` warns if it is off.
* For backups: a USB stick for the backup key, and an encrypted external drive for copies
  of the backups (format it as APFS, encrypted, in Disk Utility).

## One-time setup

From the project folder:

```bash
scripts/mac/setup.sh
```

It installs Ollama, Python 3.12, Node.js, Tesseract and age with Homebrew, creates the
`.venv` Python environment, writes `.env` for the Mac (readable only by you), downloads the
AI model (`gemma4:e4b-it-qat`, about 6 GB, first time only) and builds the web UI. The
database is one SQLite file, `data/smsf_auditor.db`, created through the migrations on the
first start.

## Moving from PostgreSQL

Earlier versions kept the data in PostgreSQL. Before anything else, check whether it holds
anything (read-only; nothing is changed):

```bash
scripts/mac/check_postgres.sh
```

It ends with one of these verdicts:

* **nothing to copy**: no PostgreSQL database, or an empty one. Carry on.
* **synthetic only**: only demo funds. Nothing needs copying; the demo can be reloaded.
* **copy needed**: there are client funds. Copy them (the source is only read; the target
  must not exist yet). The command the check prints includes your user name:

  ```bash
  .venv/bin/pip install psycopg2-binary
  ```

  ```bash
  .venv/bin/python scripts/migrate_postgres_to_sqlite.py --source postgresql+psycopg2://$USER@localhost:5432/smsf_auditor --target data/smsf_auditor.db
  ```

  It copies all ten tables keeping every id, checks row counts and a SHA-256 of every
  table against the source, upgrades the copy, checks the audit trail again and runs the
  integrity checks. The report is saved beside the database
  (`smsf_auditor.db.migration-report.json`). Then set
  `DATABASE_URL=sqlite:///./data/smsf_auditor.db` in `.env` (or delete the line): the app refuses to start while `.env` still points at PostgreSQL, so an
  empty database is never used by mistake.

Keep the PostgreSQL data until the first encrypted backup and restore drill have passed.

## Each session

```bash
scripts/mac/start.sh
```

This:

1. updates the database schema if needed, after a backup (or, before backups are set up,
   a local safety copy in `data/safety-copies/`);
2. makes the daily encrypted backup if the last one is a day old;
3. starts Ollama and loads the model, then the API and the UI;
4. prints a health check (the model that reads fund data, the firm AI rules version, free
   disk space, anything that needs attention about backups) and checks that nothing
   listens beyond this Mac;
5. opens <http://localhost:3000>.

After a `git pull`, `start.sh` rebuilds the web UI by itself (about a minute) if its code
changed.

```bash
scripts/mac/stop.sh
```

This makes an encrypted backup, then stops everything and frees the Mac's memory. Use
`scripts/mac/stop.sh --no-backup` to skip the backup.

## Encrypted backups

Backups are encrypted with [age](https://age-encryption.org). The Mac keeps only the
public key, which can make backups but not open them. The private key lives on a USB
stick and on paper, never on the Mac. **Automated backups stay off until you have
completed this set-up**, including a test restore.

With the USB stick plugged in:

```bash
scripts/mac/backup_setup.sh /Volumes/<USB stick>
```

It creates the key pair (private key on the stick), asks you to make a second copy (print
it, or write the `AGE-SECRET-KEY-1...` line by hand) and store the two in different places,
then makes a test backup and restores it with the key on the stick. Only then does it turn
on backups on stop, at start-up and (if you choose) daily at 12:40. Eject the stick and
store it.

For copies off the Mac, set the encrypted external drive in `.env`, for example
`BACKUP_COPY_DIRS=/Volumes/SMSF-Backup`. A copy goes there whenever the drive is plugged
in; the start-up check warns after 7 days without one.

Backups go to `~/SMSF-Auditor-Backups` (`BACKUP_DIR`). 30 daily and 12 monthly are kept.

**Restore drill, every quarter** (decrypts and checks a backup, changes nothing):

```bash
scripts/mac/restore.sh --drill --identity /Volumes/<USB stick>/smsf-backup-key.txt
```

**Restore** (replaces the current data; the current data is moved to
`data/pre-restore-<time>/`, not deleted):

```bash
scripts/mac/stop.sh --no-backup
```

```bash
scripts/mac/restore.sh --identity /Volumes/<USB stick>/smsf-backup-key.txt
```

A backup from an older version of the app is upgraded as it is restored; one from a newer
version is refused.

## Choosing the model

The default `gemma4:e4b-it-qat` is about 6 GB, which leaves room on a 16 GB Mac for the API
and the UI. To compare models on the synthetic demo fund (nothing is written to your
database):

```bash
ollama pull gemma4:e2b
```

```bash
.venv/bin/python scripts/benchmark_llm.py gemma4:e4b-it-qat gemma4:e2b
```

To switch, set `OLLAMA_MODEL` in `.env` and restart. Models of 9 GB or more (for example
the default `gemma4:e4b` tag) leave the Mac short of memory when everything else is running.

## Benchmark

With the other apps closed:

```bash
scripts/mac/benchmark.sh --repeat 5 --ollama gemma4:e4b-it-qat
```

It times database creation, loading the demo, a test run, every PDF report and Excel
export, the integrity check, an encrypted backup and its restore drill, and (with
`--ollama`) explaining every finding with the local model, on throwaway synthetic data.
Results print and are saved in `benchmarks/`.

## Regulatory research with Claude (optional, off by default)

The **Regulatory research** page can ask Claude general questions about the law and
published guidance. It never sends fund data. Turn it on only with your employer's
written authorisation, by setting in `.env`:

* `CLAUDE_ENABLED=true`;
* `CLAUDE_MODEL`: a current model id from Anthropic (a smaller model suits most questions;
  `CLAUDE_MODEL_RESEARCH` and `CLAUDE_MODEL_SUMMARY` override it per task);
* `CLAUDE_MONTHLY_TOKEN_LIMIT`, and optionally `CLAUDE_PRICE_INPUT_PER_MTOK`,
  `CLAUDE_PRICE_OUTPUT_PER_MTOK` and `CLAUDE_MONTHLY_BUDGET`;
* credentials: `ANTHROPIC_API_KEY`, or sign in once with `ant auth login`.

Every request is shown before it is sent, must be released by you, is refused if it looks
like it contains client information, and is recorded in the disclosure log on that page.

## Settings worth knowing

| Setting in `.env` | Default | What it does |
|---|---|---|
| `LLM_PROVIDER` | `ollama` (after setup) | `offline` turns AI off; templates explain findings. |
| `OLLAMA_MODEL` | `gemma4:e4b-it-qat` | The local model. |
| `EXPLAIN_ON_RUN` | `true` | `false`: runs are faster; click **Explain with AI** on a finding when you want one. |
| `LLM_CONCURRENCY` | `2` | Explanations requested at once. |
| `OLLAMA_KEEP_ALIVE` | `30m` | How long the model stays in memory after the last request. |
| `BACKUP_COPY_DIRS` | (none) | Encrypted external drives for backup copies, separated by `:`. |
| `CLAUDE_ENABLED` | `false` | See above. |

## Network

The API (8000), the UI (3000) and Ollama (11434) listen on 127.0.0.1 only, and `start.sh`
stops if any of them is reachable from the network. Using the app from another computer
is not supported until logins and access controls are in place (roadmap Phase 4).

## Firm rules for the AI

`knowledge/firm/approved_rules.md` holds the rules the registered SMSF auditor approves
for the AI. It ships as a draft and is not given to the model until its `status` line
says `approved`. After the review, also fill in `version`, `reviewed_by` and
`reviewed_on`. The start-up health check shows which version is in use.
