#!/bin/sh
# Container entrypoint: the API (with the job worker in-process) and, if configured, the Discord gateway.
set -e
PORT="${PORT:-8000}"
if [ -n "$DISCORD_BOT_TOKEN" ] && [ -n "$DISCORD_GATEWAY_SECRET" ]; then
  # restarted if it drops (token revoked, network blip); it waits for the API to come up on its own
  (while true; do
    WAYFARE_API_URL="http://127.0.0.1:$PORT" /app/discord_gateway/.venv/bin/python /app/discord_gateway/gateway.py
    sleep 10
  done) &
fi
# --limit-concurrency: past 200 open requests/sockets new ones get 503 instead of eating the instance's memory
exec /app/api/.venv/bin/uvicorn api.main:app --host 0.0.0.0 --port "$PORT" --limit-concurrency 200 --timeout-keep-alive 5
