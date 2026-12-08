#!/usr/bin/env bash
# Back up the database and uploaded documents to $BACKUP_DIR. Keeps the newest 30 database dumps.
set -euo pipefail
source "$(dirname "$0")/common.sh"
require_mac

mkdir -p "$BACKUP_DIR/uploads"
chmod 700 "$BACKUP_DIR"
"$PG_BIN/pg_isready" -q -h localhost || die "Postgres is not running; start it with scripts/mac/start.sh first."

stamp="$(date +%Y%m%d-%H%M%S)"
say "Backing up the database to $BACKUP_DIR/db-$stamp.dump"
"$PG_BIN/pg_dump" -h localhost -Fc "$DB_NAME" >"$BACKUP_DIR/db-$stamp.dump.partial"
mv "$BACKUP_DIR/db-$stamp.dump.partial" "$BACKUP_DIR/db-$stamp.dump"

say "Copying uploaded documents"
rsync -a "$ROOT/data/uploads/" "$BACKUP_DIR/uploads/" 2>/dev/null || true

ls -t "$BACKUP_DIR"/db-*.dump | tail -n +31 | while read -r old; do rm -f "$old"; done
say "Backup done ($(ls "$BACKUP_DIR"/db-*.dump | wc -l | tr -d ' ') dumps kept)."
