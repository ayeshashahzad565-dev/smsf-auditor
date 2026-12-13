#!/usr/bin/env bash
# Daily encrypted backup with launchd (runs on wake if the Mac was asleep at the time).
# Usage: scripts/mac/backup_schedule.sh install | remove
set -euo pipefail
source "$(dirname "$0")/common.sh"
require_mac
label="com.smsf-auditor.backup"
plist="$HOME/Library/LaunchAgents/$label.plist"
case "${1:-}" in
  install)
    [[ -f "$ROOT/config/backup-activated.json" ]] || die "Backups are not activated yet: run scripts/mac/backup_setup.sh"
    mkdir -p "$HOME/Library/LaunchAgents" "$LOG_DIR"
    cat >"$plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key><array>
    <string>/bin/bash</string><string>$ROOT/scripts/mac/backup.sh</string><string>--scheduled</string>
  </array>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>12</integer><key>Minute</key><integer>40</integer></dict>
  <key>StandardOutPath</key><string>$LOG_DIR/backup.log</string>
  <key>StandardErrorPath</key><string>$LOG_DIR/backup.log</string>
</dict></plist>
PLIST
    launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
    launchctl bootstrap "gui/$(id -u)" "$plist"
    say "Daily backup scheduled at 12:40 (log: $LOG_DIR/backup.log)" ;;
  remove)
    launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
    rm -f "$plist"
    say "Daily backup removed" ;;
  *) die "Usage: scripts/mac/backup_schedule.sh install | remove" ;;
esac
