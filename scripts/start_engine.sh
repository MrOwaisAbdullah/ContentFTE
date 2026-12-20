#!/bin/sh
# Container entrypoint for the engine. Defaults match the old CMD (uvicorn, 2 workers, port 7860, no migration).
#   RUN_MIGRATIONS=1   run `alembic upgrade head` first (a no-op when the schema is current)
#   WEB_WORKERS=1      uvicorn workers (use 1 with ENGINE_JOBS=1 on a small host)
#   PORT=7860
set -e
BIN=/home/user/app/.venv/bin
if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
  "$BIN/alembic" upgrade head
fi
exec "$BIN/uvicorn" main:app --host 0.0.0.0 --port "${PORT:-7860}" --workers "${WEB_WORKERS:-2}"
