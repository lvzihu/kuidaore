#!/usr/bin/env bash
set -euo pipefail

REAL_PROFILE="$HOME/Library/Application Support/Google/Chrome"
COPY_DIR="$HOME/.kuidaore/chrome-profile"
CHROME_BIN="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
DEBUG_PORT=9222
AUTO_YES=false
KEEP_ALIVE=false
for arg in "$@"; do
  [[ "$arg" == "--yes" ]] && AUTO_YES=true
  [[ "$arg" == "--keep-alive" ]] && KEEP_ALIVE=true
done

echo "This will quit Chrome, copy your real profile (cookies/logins/autofill)"
echo "to $COPY_DIR (outside this repo), and relaunch Chrome in remote-debug mode"
echo "against that copy. Save any unsaved work in Chrome now."
if [[ "$AUTO_YES" != true ]]; then
  read -r -p "Continue? [y/N] " confirm
  [[ "$confirm" == "y" || "$confirm" == "Y" ]] || { echo "Aborted."; exit 1; }
fi

echo "Quitting Chrome..."
osascript -e 'quit app "Google Chrome"' 2>/dev/null || true

# Wait for the profile lock to actually release instead of a blind sleep.
for i in $(seq 1 20); do
  pgrep -x "Google Chrome" >/dev/null 2>&1 || break
  sleep 0.5
done
if pgrep -x "Google Chrome" >/dev/null 2>&1; then
  echo "Chrome is still running — quit it manually and re-run this script." >&2
  exit 1
fi

echo "Copying profile (fresh snapshot, since ingestion is once-per-trip)..."
rm -rf "$COPY_DIR"
mkdir -p "$COPY_DIR"
# Exclude cache dirs — they can be gigabytes and add nothing needed for
# auth/autofill (Cookies, Login Data, Web Data, Preferences all come along).
rsync -a \
  --exclude 'Cache/' \
  --exclude 'Code Cache/' \
  --exclude 'GPUCache/' \
  --exclude 'Service Worker/' \
  --exclude 'DawnCache/' \
  --exclude 'GrShaderCache/' \
  --exclude 'ShaderCache/' \
  "$REAL_PROFILE/Default/" "$COPY_DIR/Default/"
cp "$REAL_PROFILE/Local State" "$COPY_DIR/Local State"

echo "Launching debug Chrome on the copy (port $DEBUG_PORT)..."
nohup "$CHROME_BIN" \
  --remote-debugging-port="$DEBUG_PORT" \
  --user-data-dir="$COPY_DIR" \
  --profile-directory="Default" \
  --no-first-run \
  --no-default-browser-check \
  >"/tmp/kuidaore-debug-chrome.log" 2>&1 &
CHROME_PID=$!

for i in $(seq 1 40); do
  curl -fsS "http://127.0.0.1:$DEBUG_PORT/json/version" >/dev/null 2>&1 && break
  sleep 0.25
done
if ! curl -fsS "http://127.0.0.1:$DEBUG_PORT/json/version" >/dev/null 2>&1; then
  echo "Debug Chrome did not become ready; see /tmp/kuidaore-debug-chrome.log" >&2
  exit 1
fi

echo "Debug Chrome starting. If Google Maps prompts you to sign in, your"
echo "existing session should already carry over from the copied profile."
echo "When ingestion finishes it will clean this copy up automatically"
echo "(scripts/cleanup_chrome_debug.sh) — it isn't meant to persist."

if [[ "$KEEP_ALIVE" == true ]]; then
  wait "$CHROME_PID"
fi
