#!/usr/bin/env bash
# Start the database, local AI model, API and UI. Stop everything with scripts/mac/stop.sh.
set -euo pipefail
source "$(dirname "$0")/common.sh"
require_mac
mkdir -p "$RUN_DIR" "$LOG_DIR"

say "Starting Postgres and Ollama"
brew services start "$PG_FORMULA" >/dev/null
brew services start ollama >/dev/null
wait_for "Postgres" 30 "$PG_BIN/pg_isready" -q -h localhost
wait_for "Ollama" 30 ollama_up

say "Loading $OLLAMA_MODEL into memory"
curl -sf http://127.0.0.1:11434/api/generate -d "{\"model\": \"$OLLAMA_MODEL\", \"keep_alive\": \"30m\"}" >/dev/null \
  || warn "Could not load $OLLAMA_MODEL. Run: ollama pull $OLLAMA_MODEL  (explanations fall back to templates meanwhile)"

start_bg() {  # start_bg <name> <command...>
  local name="$1"; shift
  if [[ -f "$RUN_DIR/$name.pid" ]] && kill -0 "$(cat "$RUN_DIR/$name.pid")" 2>/dev/null; then
    say "$name is already running"; return
  fi
  nohup "$@" >>"$LOG_DIR/$name.log" 2>&1 &
  echo $! >"$RUN_DIR/$name.pid"
}

[[ "$UI" == "streamlit" ]] || build_web

say "Starting the API and the UI"
start_bg api .venv/bin/uvicorn smsf_auditor.api.main:app --host "$HOST" --port "$API_PORT"
wait_for "The API" 60 curl -sf "http://127.0.0.1:$API_PORT/health"
export API_URL="http://127.0.0.1:$API_PORT"
if [[ "$UI" == "streamlit" ]]; then
  start_bg ui .venv/bin/streamlit run ui/app.py \
    --server.address "$HOST" --server.port "$UI_PORT" --server.headless true
  wait_for "The UI" 60 curl -sf "http://127.0.0.1:$UI_PORT/_stcore/health"
else
  start_bg ui "$ROOT/web/node_modules/.bin/next" start "$ROOT/web" -H "$HOST" -p "$UI_PORT"
  wait_for "The UI" 60 curl -sf "http://127.0.0.1:$UI_PORT/api/health"
fi

say "Health check"
curl -s "http://127.0.0.1:$API_PORT/health" | .venv/bin/python -c '
import json, sys
h = json.load(sys.stdin)
r = h["approved_rules"]
print("  AI model for client data:", h["llm_for_client_data"])
print("  Firm AI rules:", r["status"], "v" + str(r["version"]), "" if r["in_prompts"] else "(not used until approved)")'
echo "  Free disk space: $(df -h "$ROOT" | awk 'NR==2 {print $4}')"
last=$(ls -t "$BACKUP_DIR"/db-*.dump 2>/dev/null | head -1 || true)
echo "  Last backup: ${last:-none yet}"
assert_loopback_only "The API" "$API_PORT"
assert_loopback_only "The UI" "$UI_PORT"
assert_loopback_only "Ollama" 11434
echo "  Network: API, UI and Ollama listen on this Mac only (127.0.0.1)"

say "Ready: http://localhost:$UI_PORT"
open "http://localhost:$UI_PORT" 2>/dev/null || true
