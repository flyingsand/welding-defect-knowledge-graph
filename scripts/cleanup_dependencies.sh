#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

rm -rf "$ROOT_DIR/backend/.venv"
rm -rf "$ROOT_DIR/backend/__pycache__"
rm -rf "$ROOT_DIR/frontend/kg-frontend/node_modules"
rm -rf "$ROOT_DIR/frontend/kg-frontend/dist"
rm -rf "$ROOT_DIR/frontend/kg-frontend/.vite"
rm -f "$ROOT_DIR/frontend/kg-frontend/package-lock.json"
rm -rf "$ROOT_DIR/.pytest_cache"

echo "Cleaned project-local Python and frontend dependencies."
