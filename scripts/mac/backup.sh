#!/usr/bin/env bash
# Encrypted backup of the database and documents (age). Only the public key is on this Mac.
# Usage: scripts/mac/backup.sh [--on-stop | --startup | --scheduled | --before-migration]
# Automated runs (--on-stop, --startup, --scheduled) do nothing until backups are activated
# with scripts/mac/backup_setup.sh.
set -euo pipefail
source "$(dirname "$0")/common.sh"
require_sqlite
reason="manual"; extra=()
case "${1:-}" in
  --on-stop) reason="on-stop" ;;
  --startup) reason="startup"; extra=(--if-due) ;;
  --scheduled) reason="scheduled" ;;
  --before-migration) reason="before-migration" ;;
  "") ;;
  *) die "Unknown option $1" ;;
esac
"$PY" -m smsf_auditor.backup create --reason "$reason" "${extra[@]}"
