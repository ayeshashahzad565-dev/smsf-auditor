#!/usr/bin/env bash
# Restore the database and documents from a backup. Replaces the current data.
# Usage: scripts/mac/restore.sh [path/to/db-YYYYmmdd-HHMMSS.dump]   (default: newest)
set -euo pipefail
source "$(dirname "$0")/common.sh"
require_mac

dump="${1:-$(ls -t "$BACKUP_DIR"/db-*.dump 2>/dev/null | head -1 || true)}"
[[ -n "$dump" && -f "$dump" ]] || die "No backup found in $BACKUP_DIR."
[[ ! -f "$RUN_DIR/api.pid" ]] || die "Stop the app first: scripts/mac/stop.sh --no-backup"

read -r -p "Replace the current database and documents with $(basename "$dump")? Type 'restore' to continue: " answer
[[ "$answer" == "restore" ]] || die "Cancelled."

brew services start "$PG_FORMULA" >/dev/null
wait_for "Postgres" 30 "$PG_BIN/pg_isready" -q -h localhost
say "Restoring the database"
"$PG_BIN/pg_restore" -h localhost --clean --if-exists --no-owner -d "$DB_NAME" "$dump"
say "Restoring documents"
rsync -a "$BACKUP_DIR/uploads/" "$ROOT/data/uploads/"
say "Restore complete. Start the app with scripts/mac/start.sh"
