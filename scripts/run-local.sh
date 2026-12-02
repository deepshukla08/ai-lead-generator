#!/usr/bin/env bash
# Run the whole stack on this machine without Docker, for demos.
#
#   DATA_DIR=/tmp/agentsdr KEY_ENV_FILE=../somewhere/.env scripts/run-local.sh start
#   scripts/run-local.sh stop
#
# Needs: Postgres 16+ with pgvector, Redis, uv, Node. Everything binds to
# 127.0.0.1. KEY_ENV_FILE is any env file that defines GEMINI_API_KEY; it is
# loaded only into the ai-service process and never printed.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA_DIR="${DATA_DIR:-/tmp/agentsdr-demo}"
PG_BIN="${PG_BIN:-$(dirname "$(command -v pg_ctl)")}"
PG_PORT="${PG_PORT:-55432}"
REDIS_PORT="${REDIS_PORT:-56379}"
API_PORT="${API_PORT:-8010}"
AI_PORT="${AI_PORT:-8011}"
WEB_PORT="${WEB_PORT:-3010}"
LLM_MODEL="${LLM_MODEL:-gemini-3.5-flash-lite}"
LLM_PROVIDER="${LLM_PROVIDER:-gemini}"
PY="$ROOT/.venv/bin"
LOGS="$DATA_DIR/logs"
PIDS="$DATA_DIR/pids"

common_env() {
  export ENVIRONMENT=local LOG_LEVEL=INFO
  export DATABASE_URL="postgresql+asyncpg://agentsdr@127.0.0.1:$PG_PORT/agentsdr"
  export REDIS_URL="redis://127.0.0.1:$REDIS_PORT/0"
  export API_URL="http://127.0.0.1:$API_PORT"
  export AI_SERVICE_URL="http://127.0.0.1:$AI_PORT"
  export STORAGE_LOCAL_PATH="$DATA_DIR/storage"
  export CORS_ORIGINS="[\"http://127.0.0.1:$WEB_PORT\",\"http://localhost:$WEB_PORT\"]"
}

spawn() { # name, workdir, command...
  local name=$1 dir=$2; shift 2
  # cd first, then background only the command, so $! is the real process.
  (cd "$dir" || exit 1; nohup "$@" >"$LOGS/$name.log" 2>&1 & echo $! >"$PIDS/$name.pid")
}

start() {
  mkdir -p "$LOGS" "$PIDS" "$DATA_DIR/storage"
  if [ ! -d "$DATA_DIR/pg" ]; then
    "$PG_BIN/initdb" -D "$DATA_DIR/pg" -U agentsdr --auth=trust -E UTF8 >/dev/null
  fi
  "$PG_BIN/pg_ctl" -D "$DATA_DIR/pg" -l "$LOGS/postgres.log" \
    -o "-p $PG_PORT -k '' -c listen_addresses=127.0.0.1" start >/dev/null 2>&1
  sleep 2
  "$PG_BIN/createdb" -h 127.0.0.1 -p "$PG_PORT" -U agentsdr agentsdr 2>/dev/null || true
  redis-server --port "$REDIS_PORT" --bind 127.0.0.1 --daemonize yes \
    --dir "$DATA_DIR" --logfile "$LOGS/redis.log" --save "" --pidfile "$PIDS/redis.pid"

  common_env
  (cd "$ROOT/apps/api" && "$PY/alembic" upgrade head >/dev/null)

  spawn sites "$ROOT" "$PY/python" demo/serve_sites.py
  spawn api "$ROOT/apps/api" "$PY/uvicorn" app.main:app --host 127.0.0.1 --port "$API_PORT"
  # The key file is sourced in a subshell for this one process, then our own
  # settings are re-applied so nothing in it can redirect the database.
  (
    set -a
    if [ -n "${KEY_ENV_FILE:-}" ]; then . "$KEY_ENV_FILE"; fi
    set +a
    common_env
    export LLM_PROVIDER LLM_MODEL
    spawn ai "$ROOT/apps/ai-service" "$PY/uvicorn" ai_service.main:app --host 127.0.0.1 --port "$AI_PORT"
  )
  (
    export FETCH_ALLOW_LOOPBACK=true # demo prospects are served on loopback
    spawn worker "$ROOT/apps/worker" "$PY/arq" worker.main.WorkerSettings
  )
  (
    export NEXT_PUBLIC_API_URL="http://127.0.0.1:$API_PORT"
    spawn web "$ROOT/apps/frontend" npx next dev -H 127.0.0.1 -p "$WEB_PORT"
  )
  echo "AgentSDR: http://127.0.0.1:$WEB_PORT  (API http://127.0.0.1:$API_PORT/docs, logs $LOGS)"
}

stop() {
  for name in web worker ai api sites redis; do
    if [ -f "$PIDS/$name.pid" ]; then
      kill "$(cat "$PIDS/$name.pid")" 2>/dev/null || true
      rm -f "$PIDS/$name.pid"
    fi
  done
  # npx leaves next's own process behind; find it by its unique arguments.
  pkill -f "next dev -H 127.0.0.1 -p $WEB_PORT" 2>/dev/null || true
  "$PG_BIN/pg_ctl" -D "$DATA_DIR/pg" stop >/dev/null 2>&1 || true
  echo "stopped"
}

case "${1:-start}" in
  start) start ;;
  stop) stop ;;
  *) echo "usage: $0 start|stop" >&2; exit 1 ;;
esac
