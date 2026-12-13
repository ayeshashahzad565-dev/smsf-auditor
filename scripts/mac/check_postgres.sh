#!/usr/bin/env bash
# Decision D1, read-only: does this Mac hold app data in PostgreSQL that must be copied to SQLite?
# It reads only. It does not start, stop, change or delete anything.
set -uo pipefail
source "$(dirname "$0")/common.sh"

say "1. PostgreSQL service (Homebrew)"
brew services list 2>/dev/null | grep -i postgres || echo "   No Homebrew PostgreSQL service."

say "2. The app's database"
PSQL="$(command -v psql || ls /opt/homebrew/opt/postgresql@16/bin/psql 2>/dev/null || true)"
verdict="none"
if [[ -z "$PSQL" ]]; then
  echo "   psql is not installed: there is no PostgreSQL database on this Mac."
elif ! "$PSQL" -h localhost -d postgres -Atc "select 1" >/dev/null 2>&1; then
  echo "   PostgreSQL is installed but not running, so its data cannot be read."
  echo "   To check it: brew services start postgresql@16 ; run this script again ; brew services stop postgresql@16"
  verdict="unknown"
elif ! "$PSQL" -h localhost -d smsf_auditor -Atc "select 1" >/dev/null 2>&1; then
  echo "   No database named smsf_auditor."
else
  "$PSQL" -h localhost -d smsf_auditor -Atc "select 'funds', count(*) from funds union all
    select 'audits', count(*) from audits union all select 'documents', count(*) from documents union all
    select 'audit log entries', count(*) from audit_log" 2>/dev/null | sed 's/|/: /; s/^/   /'
  echo "   Funds:"
  "$PSQL" -h localhost -d smsf_auditor -Atc "select name, data_classification from funds order by id" 2>/dev/null \
    | sed 's/|/ (/; s/$/)/; s/^/     /'
  real="$("$PSQL" -h localhost -d smsf_auditor -Atc "select count(*) from funds where data_classification <> 'synthetic'" 2>/dev/null || echo 1)"
  total="$("$PSQL" -h localhost -d smsf_auditor -Atc "select count(*) from audits" 2>/dev/null || echo 1)"
  if [[ "$real" != "0" ]]; then verdict="copy"; elif [[ "$total" != "0" ]]; then verdict="synthetic"; fi
fi

say "3. Docker volume from the old docker-compose setup"
if command -v docker >/dev/null; then docker volume ls 2>/dev/null | grep -i pgdata || echo "   None."; else echo "   Docker is not installed."; fi

say "4. Earlier backups and the SQLite file"
ls -la "$BACKUP_DIR" 2>/dev/null | sed 's/^/   /' || echo "   No backup folder at $BACKUP_DIR."
ls -la "$ROOT/data/smsf_auditor.db" 2>/dev/null | sed 's/^/   /' || echo "   No SQLite database yet."

say "Verdict"
case "$verdict" in
  none) echo "   Nothing to copy. Set DATABASE_URL=sqlite:///./data/smsf_auditor.db in .env (or delete that line)." ;;
  synthetic) echo "   Only synthetic funds: nothing needs copying. Set DATABASE_URL=sqlite:///./data/smsf_auditor.db in .env
   and load the demo again from the app. Keep PostgreSQL until you are happy, then remove it yourself." ;;
  copy) echo "   PostgreSQL holds non-synthetic funds: copy them before anything else:
     .venv/bin/pip install psycopg2-binary
     .venv/bin/python scripts/migrate_postgres_to_sqlite.py --source postgresql+psycopg2://${USER:-$(whoami)}@localhost:5432/smsf_auditor --target data/smsf_auditor.db
   Then set DATABASE_URL=sqlite:///./data/smsf_auditor.db in .env. Keep PostgreSQL and its data." ;;
  unknown) echo "   Unknown until PostgreSQL is running (see step 2)." ;;
esac
