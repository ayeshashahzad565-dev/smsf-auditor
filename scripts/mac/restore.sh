#!/usr/bin/env bash
# Restore from an encrypted backup, or run the quarterly restore drill.
#   scripts/mac/restore.sh --drill --identity /Volumes/KEY/smsf-backup-key.txt [archive]
#       decrypts and checks a backup (default: the newest) without changing anything
#   scripts/mac/restore.sh --identity /Volumes/KEY/smsf-backup-key.txt [archive]
#       replaces the current data; the current data is moved to data/pre-restore-<time>/ first
set -euo pipefail
source "$(dirname "$0")/common.sh"
drill=0; identity=""; archive=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --drill) drill=1 ;;
    --identity) identity="${2:-}"; shift ;;
    *) archive="$1" ;;
  esac
  shift
done
[[ -n "$identity" ]] || die "Give the private key file: --identity /Volumes/<USB>/smsf-backup-key.txt"
if [[ "$drill" == 1 ]]; then
  "$PY" -m smsf_auditor.backup verify --identity "$identity" ${archive:+"$archive"}
  exit
fi
[[ ! -f "$RUN_DIR/api.pid" ]] || ! kill -0 "$(cat "$RUN_DIR/api.pid")" 2>/dev/null \
  || die "Stop the app first: scripts/mac/stop.sh --no-backup"
"$PY" -m smsf_auditor.backup restore --identity "$identity" ${archive:+"$archive"}
say "Start the app with scripts/mac/start.sh"
