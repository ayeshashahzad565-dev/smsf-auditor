#!/usr/bin/env bash
# Back up, then stop the UI, API and local AI model (frees the Mac's memory).
# Usage: scripts/mac/stop.sh [--no-backup]
set -euo pipefail
source "$(dirname "$0")/common.sh"
require_mac

if [[ "${1:-}" != "--no-backup" && -x "$ROOT/scripts/mac/backup.sh" ]]; then
  "$ROOT/scripts/mac/backup.sh" --on-stop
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

say "Stopping Ollama"
brew services stop ollama >/dev/null || true
say "Stopped."
