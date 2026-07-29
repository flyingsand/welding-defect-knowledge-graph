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
PNPM_CMD=()
BACKEND_PID=""
FRONTEND_PID=""
NEO4J_PASSWORD_EFFECTIVE="${NEO4J_PASSWORD:-change-me-before-sharing}"
PYTHON_DEPS_STAMP="$BACKEND_DIR/.venv/.requirements.sha256"
FRONTEND_DEPS_STAMP="$FRONTEND_DIR/node_modules/.pnpm-lock.sha256"

terminate_process_tree() {
  local pid="$1"
  local child
  [[ -n "$pid" ]] || return 0
  kill -0 "$pid" 2>/dev/null || return 0
  while IFS= read -r child; do
    [[ -n "$child" ]] && terminate_process_tree "$child"
  done < <(pgrep -P "$pid" 2>/dev/null || true)
  kill -TERM "$pid" 2>/dev/null || true
}

wait_for_process_exit() {
  local pid="$1"
  local attempt
  for attempt in {1..30}; do
    kill -0 "$pid" 2>/dev/null || return 0
    sleep 0.1
  done
  kill -KILL "$pid" 2>/dev/null || true
}

cleanup() {
  trap - INT TERM EXIT
  if [[ -n "$FRONTEND_PID" ]]; then
    terminate_process_tree "$FRONTEND_PID"
    wait_for_process_exit "$FRONTEND_PID"
  fi
  if [[ -n "$BACKEND_PID" ]]; then
    terminate_process_tree "$BACKEND_PID"
    wait_for_process_exit "$BACKEND_PID"
  fi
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

stop_stale_project_listener() {
  local port="$1"
  local role="$2"
  local pid cwd command
  while IFS= read -r pid; do
    [[ -n "$pid" ]] || continue
    cwd="$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -n 1)"
    command="$(ps -p "$pid" -o command= 2>/dev/null || true)"
    if [[ "$role" == "backend" && "$cwd" == */焊接缺陷检测知识图谱/backend \
          && "$command" == *"from app import app"* ]] \
       || [[ "$role" == "frontend" && "$cwd" == */焊接缺陷检测知识图谱/frontend/kg-frontend \
          && ("$command" == *vite* || "$command" == *pnpm*) ]]; then
      echo "Stopping stale project $role process $pid on port $port..."
      terminate_process_tree "$pid"
      wait_for_process_exit "$pid"
    fi
  done < <(lsof -nP -t -iTCP:"$port" -sTCP:LISTEN 2>/dev/null | sort -u)
}

require_command "$PYTHON_BIN"
require_command docker
require_command lsof
require_command pgrep
require_command ps

if ! docker info >/dev/null 2>&1; then
  echo "Docker is not running. Start Docker and rerun this script." >&2
  exit 1
fi

# The script runs the backend and frontend on the host. Stop this project's
# Compose app services first so they do not compete for ports 5001 and 3000.
if docker compose -f "$ROOT_DIR/docker-compose.yml" ps --status running --services 2>/dev/null \
    | grep -Eq '^(backend|frontend)$'; then
  echo "Stopping Docker backend/frontend before starting local development servers..."
  docker compose -f "$ROOT_DIR/docker-compose.yml" stop backend frontend
fi

stop_stale_project_listener "$BACKEND_PORT" backend
stop_stale_project_listener "$FRONTEND_PORT" frontend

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

PYTHON_DEPS_HASH="$(shasum -a 256 "$BACKEND_DIR/requirements.txt" | awk '{print $1}')"
if [[ ! -f "$PYTHON_DEPS_STAMP" ]] || [[ "$(cat "$PYTHON_DEPS_STAMP")" != "$PYTHON_DEPS_HASH" ]]; then
  echo "Backend dependencies changed; installing..."
  "$BACKEND_DIR/.venv/bin/python" -m pip install \
    --disable-pip-version-check \
    --index-url "$PYPI_INDEX_URL" \
    -r "$BACKEND_DIR/requirements.txt"
  printf '%s\n' "$PYTHON_DEPS_HASH" > "$PYTHON_DEPS_STAMP"
else
  echo "Backend dependencies are unchanged; reusing $BACKEND_DIR/.venv"
fi

if command -v pnpm >/dev/null 2>&1; then
  PNPM_CMD=(pnpm)
elif command -v corepack >/dev/null 2>&1; then
  PNPM_CMD=(corepack pnpm)
else
  echo "Missing pnpm. Install pnpm or use a Node.js release that includes Corepack." >&2
  exit 1
fi

FRONTEND_DEPS_HASH="$(shasum -a 256 "$FRONTEND_DIR/pnpm-lock.yaml" "$FRONTEND_DIR/package.json" | shasum -a 256 | awk '{print $1}')"
if [[ ! -d "$FRONTEND_DIR/node_modules" ]] || [[ ! -f "$FRONTEND_DEPS_STAMP" ]] || [[ "$(cat "$FRONTEND_DEPS_STAMP")" != "$FRONTEND_DEPS_HASH" ]]; then
  echo "Frontend dependencies changed; installing..."
  (cd "$FRONTEND_DIR" && "${PNPM_CMD[@]}" install --frozen-lockfile --registry "$PNPM_REGISTRY")
  printf '%s\n' "$FRONTEND_DEPS_HASH" > "$FRONTEND_DEPS_STAMP"
else
  echo "Frontend dependencies are unchanged; reusing $FRONTEND_DIR/node_modules"
fi

echo "Starting the project Neo4j container..."
docker compose -f "$ROOT_DIR/docker-compose.yml" up -d --wait neo4j

echo "Starting backend at http://127.0.0.1:$BACKEND_PORT"
(
  cd "$BACKEND_DIR"
  export PORT="$BACKEND_PORT"
  export DB_PATH="${DB_PATH:-$BACKEND_DIR/knowledge.db}"
  export UPLOAD_DIR="${UPLOAD_DIR:-$BACKEND_DIR/uploads}"
  export NEO4J_URI="${NEO4J_URI:-bolt://localhost:7687}"
  export NEO4J_USER="${NEO4J_USER:-neo4j}"
  export NEO4J_PASS="${NEO4J_PASS:-$NEO4J_PASSWORD_EFFECTIVE}"
  exec "$BACKEND_DIR/.venv/bin/python" -c \
    "import os; from app import app; app.run(host='127.0.0.1', port=int(os.environ['PORT']), debug=False, use_reloader=False)"
) &
BACKEND_PID="$!"

echo "Starting frontend at http://127.0.0.1:$FRONTEND_PORT"
(
  cd "$FRONTEND_DIR"
  export VITE_API_TARGET="http://127.0.0.1:$BACKEND_PORT"
  exec \
    "${PNPM_CMD[@]}" run dev --host 127.0.0.1 --port "$FRONTEND_PORT"
) &
FRONTEND_PID="$!"

echo "Press Ctrl+C to stop the frontend and backend. Neo4j data is retained."
wait "$BACKEND_PID" "$FRONTEND_PID"
