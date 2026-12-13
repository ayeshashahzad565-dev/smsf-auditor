#!/usr/bin/env bash
# Benchmark the app on this Mac with the synthetic fund (throwaway data; nothing else touched).
# Usage: scripts/mac/benchmark.sh [--repeat N] [--ollama MODEL]
# Results print and are saved to benchmarks/. Run with other apps closed for comparable numbers.
set -euo pipefail
source "$(dirname "$0")/common.sh"
"$PY" scripts/benchmark.py "$@"
