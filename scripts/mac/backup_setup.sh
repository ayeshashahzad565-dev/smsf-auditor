#!/usr/bin/env bash
# One-time set-up of encrypted backups. Plug in a USB stick first.
# Usage: scripts/mac/backup_setup.sh /Volumes/<USB stick> [--also-recipient age1...]
#   1. Creates the key pair. The private key is written to the USB stick only; this Mac keeps
#      the public key, which can encrypt backups but never open them.
#   2. You make a second copy of the private key (print it, or write it down) and store both
#      copies away from the Mac.
#   3. A test backup is made and restored with the key on the USB stick.
#   4. Only then are automated backups switched on (on stop, at start-up, and daily).
set -euo pipefail
source "$(dirname "$0")/common.sh"
require_mac
require_sqlite
volume="${1:-}"; shift || true
[[ "$volume" == /Volumes/* && -d "$volume" ]] || die "Give the USB stick's folder, e.g. /Volumes/BACKUPKEY"
key="$volume/smsf-backup-key.txt"
extra=()
while [[ $# -gt 0 ]]; do
  [[ "$1" == "--also-recipient" ]] && extra+=(--also-recipient "$2") && shift
  shift
done

if [[ ! -f "$key" ]]; then
  say "Creating the backup key pair (private key on $volume only)"
  "$PY" -m smsf_auditor.backup init-key --identity-out "$key" "${extra[@]}"
else
  say "Using the existing key on $volume"
fi

cat <<MSG

  Make a second copy of the private key now, and keep it away from this Mac:
    - print $key, or copy its last line (AGE-SECRET-KEY-1...) by hand onto paper;
    - store the paper and the USB stick in different safe places.
  Without the private key, no backup can ever be opened. Do not copy it onto this Mac.

MSG
read -r -p "Type 'stored' once the second copy is made and stored safely: " answer
[[ "$answer" == "stored" ]] || die "Not activated. Run this again when the copy is stored."

say "Making a test backup and restoring it with the key on $volume"
"$PY" -m smsf_auditor.backup activate --identity "$key" --paper-copy-stored

read -r -p "Also back up automatically every day at 12:40 (launchd)? [y/N] " daily
[[ "$daily" =~ ^[Yy] ]] && "$ROOT/scripts/mac/backup_schedule.sh" install

say "Done. Eject the USB stick and store it. Backups run on stop and at start-up when a day old."
echo "  Set BACKUP_COPY_DIRS in .env to an encrypted external drive (e.g. /Volumes/SMSF-Backup) for copies off this Mac."
