#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3.11 or newer is required."
  exit 1
fi
if ! command -v npm >/dev/null 2>&1; then
  echo "Node.js 22.13 or newer and npm are required."
  exit 1
fi

if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
fi
.venv/bin/python -m pip install -e .
npm --prefix dashboard-ui ci
.venv/bin/python cli.py demo-seed

echo
echo "Kuidaore V1 is installed with a fictional read-only demo."
echo "Start it with: ./scripts/start_kuidaore.sh"
