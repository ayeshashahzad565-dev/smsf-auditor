#!/usr/bin/env bash
# One-time setup of the SMSF Auditor on an Apple Silicon Mac. Safe to re-run.
set -euo pipefail
source "$(dirname "$0")/common.sh"
require_mac

say "Installing Postgres 16, Ollama, Python 3.12, Node.js and Tesseract (OCR) with Homebrew"
brew install "$PG_FORMULA" ollama python@3.12 node tesseract
PG_BIN="$(brew --prefix "$PG_FORMULA")/bin"

say "Starting Postgres and creating the '$DB_NAME' database"
brew services start "$PG_FORMULA"
wait_for "Postgres" 30 "$PG_BIN/pg_isready" -q -h localhost
"$PG_BIN/psql" -h localhost -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$DB_NAME'" | grep -q 1 \
  || "$PG_BIN/createdb" -h localhost "$DB_NAME"

say "Creating the Python environment (.venv)"
[[ -d .venv ]] || "$(brew --prefix python@3.12)/bin/python3.12" -m venv .venv
.venv/bin/pip install --upgrade pip -q
.venv/bin/pip install -r requirements.txt -q

if [[ ! -f .env ]]; then
  say "Writing .env for this Mac (Postgres + local Ollama model)"
  .venv/bin/python - "$DB_NAME" "$OLLAMA_MODEL" <<'PY'
import getpass, re, sys
from pathlib import Path
db, model = sys.argv[1], sys.argv[2]
values = {
    "DATABASE_URL": f"postgresql+psycopg2://{getpass.getuser()}@localhost:5432/{db}",
    "LLM_PROVIDER": "ollama",
    "OLLAMA_MODEL": model,
}
text = Path(".env.example").read_text()
for key, value in values.items():
    text = re.sub(rf"^{key}=.*$", f"{key}={value}", text, flags=re.M)
Path(".env").write_text(text)
PY
else
  warn ".env already exists; left unchanged. Check DATABASE_URL, LLM_PROVIDER=ollama and OLLAMA_MODEL in it."
fi

say "Starting Ollama and downloading the model $OLLAMA_MODEL (several GB, first time only)"
brew services start ollama
wait_for "Ollama" 30 ollama_up
ollama pull "$OLLAMA_MODEL"

mkdir -p "$BACKUP_DIR" "$RUN_DIR" "$LOG_DIR"
chmod 700 "$BACKUP_DIR"

build_web

if ! fdesetup status 2>/dev/null | grep -q "FileVault is On"; then
  warn "FileVault is off. Turn it on (System Settings > Privacy & Security > FileVault) before any client data."
fi

say "Stopping services again; start the app with scripts/mac/start.sh"
brew services stop ollama >/dev/null
brew services stop "$PG_FORMULA" >/dev/null
say "Setup complete."
