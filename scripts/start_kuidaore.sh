#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"
"$ROOT_DIR/scripts/doctor.sh"

backend_pid=""
frontend_pid=""
cleanup() {
  [ -z "$frontend_pid" ] || kill "$frontend_pid" 2>/dev/null || true
  [ -z "$backend_pid" ] || kill "$backend_pid" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

mkdir -p data/logs
.venv/bin/python cli.py dashboard-server >data/logs/backend.log 2>&1 &
backend_pid=$!
(cd dashboard-ui && npm run dev) >data/logs/frontend.log 2>&1 &
frontend_pid=$!

for _ in $(seq 1 40); do
  if curl -fsS http://127.0.0.1:8787/api/trips >/dev/null 2>&1 \
    && curl -fsS http://localhost:3000/ >/dev/null 2>&1; then
    echo "Kuidaore is ready at http://localhost:3000"
    echo "Keep this window open. Press Control-C to stop both services."
    wait
    exit 0
  fi
  sleep 0.5
done

echo "Kuidaore did not become ready. Check data/logs/backend.log and data/logs/frontend.log."
exit 1
