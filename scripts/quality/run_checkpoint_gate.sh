#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

PYTHON_BIN="${PYTHON_BIN:-./.venv/bin/python}"
EXECUTION_MODE="${NEX_QUALITY_GATE_EXECUTION:-serial}"
PARALLEL_MAX="${NEX_QUALITY_GATE_MAX_PARALLEL:-2}"

case "$EXECUTION_MODE" in
  serial)
    exec "$PYTHON_BIN" scripts/quality/run_tiered_quality_gate.py checkpoint "$@"
    ;;
  parallel)
    if [[ "$PARALLEL_MAX" != "2" ]]; then
      echo "checkpoint gate configuration error: parallel Checkpoint Gate requires exactly 2 lanes" >&2
      exit 2
    fi
    exec "$PYTHON_BIN" scripts/quality/run_parallel_quality_gate.py checkpoint \
      --max-parallel "$PARALLEL_MAX" "$@"
    ;;
  *)
    echo "checkpoint gate configuration error: NEX_QUALITY_GATE_EXECUTION must be serial or parallel" >&2
    exit 2
    ;;
esac
