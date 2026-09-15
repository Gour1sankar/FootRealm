#!/usr/bin/env sh
set -e

alembic upgrade head
# UVICORN_RELOAD defaults to true for local dev (bind-mounted app/ dirs,
# hot reload on save). Phase 8's production compose override sets it to
# "false" so prod containers run from the built image only, with no
# reload watcher and multiple worker processes instead.
if [ "${UVICORN_RELOAD:-true}" = "true" ]; then
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
else
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers "${UVICORN_WORKERS:-2}"
fi
