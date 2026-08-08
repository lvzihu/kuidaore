#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

fail=0
check() {
  if "$@" >/dev/null 2>&1; then
    echo "✓ $*"
  else
    echo "✗ $*"
    fail=1
  fi
}

check test -x .venv/bin/python
check .venv/bin/python -c "import starlette, uvicorn, pydantic, httpx"
check test -d dashboard-ui/node_modules
check test -f dashboard-ui/package.json
check command -v node
check command -v npm

if [ -f .env ] && grep -q '^GOOGLE_MAPS_API_KEY=.' .env; then
  echo "✓ Google Maps API key configured"
else
  echo "! Google Maps API key is not configured; only enrichment/routing API calls are affected"
fi

if [ "$fail" -ne 0 ]; then
  echo "Kuidaore is not ready. Run the setup steps in README.md."
  exit 1
fi
echo "Kuidaore local runtime is ready."
