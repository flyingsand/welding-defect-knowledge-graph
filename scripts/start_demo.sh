#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend/kg-frontend"
BACKEND_PORT="${BACKEND_PORT:-5001}"
FRONTEND_PORT="${FRONTEND_PORT:-3000}"
PYPI_INDEX_URL="${PYPI_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}"
PNPM_REGISTRY="${PNPM_REGISTRY:-https://registry.npmmirror.com}"
PYTHON_BIN="${PYTHON_BIN:-python3}"
EXISTING_NEO4J_CONTAINER="${EXISTING_NEO4J_CONTAINER:-kg-neo4j}"
PNPM_CMD=()
BACKEND_PID=""
FRONTEND_PID=""
NEO4J_PASSWORD_EFFECTIVE="${NEO4J_PASSWORD:-change-me-before-sharing}"

cleanup() {
  trap - INT TERM EXIT
  [[ -n "$FRONTEND_PID" ]] && kill "$FRONTEND_PID" 2>/dev/null || true
  [[ -n "$BACKEND_PID" ]] && kill "$BACKEND_PID" 2>/dev/null || true
}
trap cleanup INT TERM EXIT

require_command() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "Missing required command: $1" >&2
    exit 1
  fi
}

port_is_free() {
  ! lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1
}

require_command "$PYTHON_BIN"
require_command docker
require_command lsof

if ! docker info >/dev/null 2>&1; then
  echo "Docker is not running. Start Docker and rerun this script." >&2
  exit 1
fi

for port in "$BACKEND_PORT" "$FRONTEND_PORT"; do
  if ! port_is_free "$port"; then
    echo "Port $port is already in use. Choose another BACKEND_PORT or FRONTEND_PORT." >&2
    exit 1
  fi
done

if [[ ! -x "$BACKEND_DIR/.venv/bin/python" ]]; then
  echo "Creating backend virtual environment..."
  "$PYTHON_BIN" -m venv "$BACKEND_DIR/.venv"
fi

echo "Installing backend dependencies..."
"$BACKEND_DIR/.venv/bin/python" -m pip install \
  --disable-pip-version-check \
  --index-url "$PYPI_INDEX_URL" \
  -r "$BACKEND_DIR/requirements.txt"

if command -v pnpm >/dev/null 2>&1; then
  PNPM_CMD=(pnpm)
elif command -v corepack >/dev/null 2>&1; then
  PNPM_CMD=(corepack pnpm)
else
  echo "Missing pnpm. Install pnpm or use a Node.js release that includes Corepack." >&2
  exit 1
fi

echo "Installing frontend dependencies..."
(cd "$FRONTEND_DIR" && "${PNPM_CMD[@]}" install --frozen-lockfile --registry "$PNPM_REGISTRY")

if docker container inspect "$EXISTING_NEO4J_CONTAINER" >/dev/null 2>&1; then
  echo "Reusing existing Neo4j container: $EXISTING_NEO4J_CONTAINER"
  docker compose -f "$ROOT_DIR/docker-compose.yml" stop neo4j >/dev/null 2>&1 || true
  docker start "$EXISTING_NEO4J_CONTAINER" >/dev/null
  EXISTING_NEO4J_AUTH="$(docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' \
    "$EXISTING_NEO4J_CONTAINER" | awk -F= '$1 == "NEO4J_AUTH" {sub(/^[^=]*=/, ""); print; exit}')"
  NEO4J_PASSWORD_EFFECTIVE="${NEO4J_PASSWORD:-${EXISTING_NEO4J_AUTH#neo4j/}}"
else
  echo "Starting project Neo4j..."
  docker compose -f "$ROOT_DIR/docker-compose.yml" up -d neo4j
fi

echo "Starting backend at http://127.0.0.1:$BACKEND_PORT"
(
  cd "$BACKEND_DIR"
  PORT="$BACKEND_PORT" \
  NEO4J_URI="${NEO4J_URI:-bolt://localhost:7687}" \
  NEO4J_USER="${NEO4J_USER:-neo4j}" \
  NEO4J_PASS="${NEO4J_PASS:-$NEO4J_PASSWORD_EFFECTIVE}" \
  "$BACKEND_DIR/.venv/bin/python" -c \
    "import os; from app import app; app.run(host='127.0.0.1', port=int(os.environ['PORT']), debug=False, use_reloader=False)"
) &
BACKEND_PID="$!"

echo "Starting frontend at http://127.0.0.1:$FRONTEND_PORT"
(
  cd "$FRONTEND_DIR"
  VITE_API_TARGET="http://127.0.0.1:$BACKEND_PORT" \
    "${PNPM_CMD[@]}" run dev --host 127.0.0.1 --port "$FRONTEND_PORT"
) &
FRONTEND_PID="$!"

echo "Press Ctrl+C to stop the frontend and backend. Neo4j data is retained."
wait "$BACKEND_PID" "$FRONTEND_PID"
