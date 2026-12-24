#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../backend"
export ADMIN_PASSWORD="${ADMIN_PASSWORD:-}"
mkdir -p datasets models exports temp static/results runs state
python compute_worker.py &
WORKER_PID=$!
trap 'kill "$WORKER_PID" 2>/dev/null || true' EXIT INT TERM
python start_api.py
