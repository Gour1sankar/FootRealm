#!/usr/bin/env sh
set -e

# Six separate Alembic environments — one per Postgres-backed module (chat
# stays on Mongo, no migrations). Each alembic.ini's script_location is a
# relative "." resolved against Alembic's *current working directory*, not
# the ini file's own location — so each must be invoked from inside its
# own migrations/<module>/ directory, not via `-c path/to/alembic.ini`
# from /app.
for module in auth match winprob social club notification; do
    (cd "migrations/$module" && alembic upgrade head)
done

# UVICORN_RELOAD defaults to true for local dev (bind-mounted app/ dir,
# hot reload on save). The production compose override sets it to "false"
# so prod containers run from the built image only, with no reload
# watcher and multiple worker processes instead.
if [ "${UVICORN_RELOAD:-true}" = "true" ]; then
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
else
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers "${UVICORN_WORKERS:-2}"
fi
