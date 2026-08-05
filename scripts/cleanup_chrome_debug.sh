#!/usr/bin/env bash
set -euo pipefail

COPY_DIR="$HOME/.kuidaore/chrome-profile"

# Chrome forks many processes (renderer, GPU, network, utility...) that all
# inherit --user-data-dir on their command line, so pgrep -f matches several
# PIDs at once. `kill "$PID"` on that multi-line string used to silently
# fail (kill can't parse a newline-joined "PID"), leaving every process
# running and the profile copy — cookies, saved passwords — on disk
# indefinitely. pkill -f signals all matches in one call; wait for all of
# them to actually exit before wiping the directory, otherwise a still-alive
# Chrome process can recreate files in it right after rm -rf.
if pgrep -f "user-data-dir=$COPY_DIR" >/dev/null 2>&1; then
  pkill -f "user-data-dir=$COPY_DIR" 2>/dev/null || true
  for i in $(seq 1 10); do
    pgrep -f "user-data-dir=$COPY_DIR" >/dev/null 2>&1 || break
    sleep 0.5
  done
fi

rm -rf "$COPY_DIR"
echo "Cleaned up debug Chrome profile copy."
