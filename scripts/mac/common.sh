# Shared settings for the Mac scripts. Sourced, not run.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

PG_FORMULA="postgresql@16"
DB_NAME="${DB_NAME:-smsf_auditor}"
OLLAMA_MODEL="${OLLAMA_MODEL:-gemma4:e4b-it-qat}"
# Keep backups off the Mac's own disk where possible: an encrypted external drive is best.
BACKUP_DIR="${BACKUP_DIR:-$HOME/SMSF-Auditor-Backups}"
# 127.0.0.1 = this Mac only. Use 0.0.0.0 only on a private network (e.g. Tailscale),
# and only once logins are in place (roadmap Phase 4): until then anyone who can reach
# the port can use the app.
# BIND applies to the web UI only. The API always listens on 127.0.0.1: the browser
# reaches it through the UI's /api proxy, so it never needs to be exposed.
BIND="${BIND:-127.0.0.1}"
API_PORT="${API_PORT:-8000}"
# UI=web (Next.js, the default) or UI=streamlit (the original prototype UI).
UI="${UI:-web}"
if [[ "$UI" == "streamlit" ]]; then UI_PORT="${UI_PORT:-8501}"; else UI_PORT="${UI_PORT:-3000}"; fi
# Next.js collects anonymous usage telemetry by default; this app stays local.
export NEXT_TELEMETRY_DISABLED=1
RUN_DIR="$ROOT/run"
LOG_DIR="$ROOT/logs"

say() { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33mWARNING:\033[0m %s\n' "$*" >&2; }
die() { printf '\033[31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

require_mac() {
  [[ "$(uname -s)" == "Darwin" && "$(uname -m)" == "arm64" ]] || die "These scripts are for Apple Silicon Macs."
  command -v brew >/dev/null || die "Homebrew is not installed. Install it from https://brew.sh, then re-run."
  PG_BIN="$(brew --prefix "$PG_FORMULA")/bin"
}

# wait_for <description> <seconds> <command...>
wait_for() {
  local what="$1" secs="$2"; shift 2
  for ((i = 0; i < secs; i++)); do
    if "$@" >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  die "$what did not start within ${secs}s."
}

ollama_up() { curl -sf http://127.0.0.1:11434/api/tags; }

# Install web dependencies and rebuild the Next.js UI when its sources changed (e.g. after git pull).
build_web() {
  local web="$ROOT/web" stamp="$ROOT/web/.next/BUILD_ID"
  command -v npm >/dev/null || die "Node.js is not installed. Run scripts/mac/setup.sh (or: brew install node)."
  if [[ ! -f "$web/node_modules/.package-lock.json" || "$web/package-lock.json" -nt "$web/node_modules/.package-lock.json" ]]; then
    say "Installing web UI dependencies"
    (cd "$web" && npm ci --no-audit --no-fund)
  fi
  if [[ ! -f "$stamp" ]] || [[ -n "$(find "$web/src" "$web/public" "$web/package-lock.json" "$web/next.config.ts" \
        -newer "$stamp" -print -quit 2>/dev/null)" ]]; then
    say "Building the web UI (about a minute, only after changes)"
    (cd "$web" && npm run build >>"$LOG_DIR/web-build.log" 2>&1) || die "Web UI build failed; see $LOG_DIR/web-build.log"
  fi
}
