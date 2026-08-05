#!/usr/bin/env bash
set -euo pipefail

COPY_DIR="$HOME/.kuidaore/chrome-profile"

PID="$(pgrep -f "user-data-dir=$COPY_DIR" || true)"
if [[ -n "$PID" ]]; then
  kill "$PID" 2>/dev/null || true
  for i in $(seq 1 10); do
    kill -0 "$PID" 2>/dev/null || break
    sleep 0.5
  done
fi

rm -rf "$COPY_DIR"
echo "Cleaned up debug Chrome profile copy."
