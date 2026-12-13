#!/usr/bin/env bash
# One-time setup of the SMSF Auditor on an Apple Silicon Mac. Safe to re-run.
set -euo pipefail
source "$(dirname "$0")/common.sh"
require_mac

say "Installing Ollama, Python 3.12, Node.js, Tesseract (OCR) and age (backup encryption) with Homebrew"
brew install ollama python@3.12 node tesseract age

say "Creating the Python environment (.venv)"
[[ -d .venv ]] || "$(brew --prefix python@3.12)/bin/python3.12" -m venv .venv
.venv/bin/pip install --upgrade pip -q
.venv/bin/pip install -r requirements.txt -q

if [[ ! -f .env ]]; then
  say "Writing .env for this Mac (SQLite + local Ollama model)"
  .venv/bin/python - "$OLLAMA_MODEL" <<'PY'
import re, sys
from pathlib import Path
values = {"LLM_PROVIDER": "ollama", "OLLAMA_MODEL": sys.argv[1]}
text = Path(".env.example").read_text()
for key, value in values.items():
    text = re.sub(rf"^{key}=.*$", f"{key}={value}", text, flags=re.M)
Path(".env").write_text(text)
PY
  chmod 600 .env
elif [[ "$(env_value DATABASE_URL)" == postgres* ]]; then
  warn ".env points at PostgreSQL from the earlier setup. Run scripts/mac/check_postgres.sh before starting."
else
  warn ".env already exists; left unchanged. Check LLM_PROVIDER=ollama and OLLAMA_MODEL in it."
fi

say "Starting Ollama and downloading the model $OLLAMA_MODEL (several GB, first time only)"
brew services start ollama
wait_for "Ollama" 30 ollama_up
ollama pull "$OLLAMA_MODEL"

mkdir -p "$BACKUP_DIR" "$RUN_DIR" "$LOG_DIR" "$ROOT/data"
chmod 700 "$BACKUP_DIR" "$ROOT/data"

build_web

if ! fdesetup status 2>/dev/null | grep -q "FileVault is On"; then
  warn "FileVault is off. Turn it on (System Settings > Privacy & Security > FileVault) before any client data."
fi

say "Stopping Ollama again; start the app with scripts/mac/start.sh"
brew services stop ollama >/dev/null
say "Setup complete."
