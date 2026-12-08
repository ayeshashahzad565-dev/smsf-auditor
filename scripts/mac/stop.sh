#!/usr/bin/env bash
# Back up, then stop the UI, API, local AI model and database (frees the Mac's memory).
# Usage: scripts/mac/stop.sh [--no-backup]
set -euo pipefail
source "$(dirname "$0")/common.sh"
require_mac

if [[ "${1:-}" != "--no-backup" ]]; then
  "$ROOT/scripts/mac/backup.sh"
fi

for name in ui api; do
  pidfile="$RUN_DIR/$name.pid"
  if [[ -f "$pidfile" ]]; then
    pid="$(cat "$pidfile")"
    if kill -0 "$pid" 2>/dev/null; then
      say "Stopping $name"
      kill "$pid"
      for _ in {1..10}; do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
      kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f "$pidfile"
  fi
done

say "Stopping Ollama and Postgres"
brew services stop ollama >/dev/null || true
brew services stop "$PG_FORMULA" >/dev/null || true
say "Stopped."
