#!/bin/sh
# Container entrypoint. ROLE picks what this container runs:
#   all    (default) API + job worker in one process + Discord relay: one small free instance (Render)
#   api    API + Discord relay; the worker runs as its own service (Northflank)
#   worker the arq job worker only
set -e
PORT="${PORT:-8000}"
ROLE="${ROLE:-all}"

if [ "$ROLE" = "worker" ]; then
  exec /app/api/.venv/bin/arq api.worker.WorkerSettings
fi
[ "$ROLE" = "api" ] && export RUN_WORKER=0

if [ -n "$DISCORD_BOT_TOKEN" ] && [ -n "$DISCORD_GATEWAY_SECRET" ]; then
  # restarted if it drops (token revoked, network blip); it waits for the API to come up on its own
  (while true; do
    WAYFARE_API_URL="http://127.0.0.1:$PORT" /app/discord_gateway/.venv/bin/python /app/discord_gateway/gateway.py
    sleep 10
  done) &
fi
# --limit-concurrency: past 200 open requests/sockets new ones get 503 instead of eating the instance's memory
exec /app/api/.venv/bin/uvicorn api.main:app --host 0.0.0.0 --port "$PORT" --limit-concurrency 200 --timeout-keep-alive 5
