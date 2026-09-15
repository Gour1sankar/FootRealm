# Build context is the repo root (see docker-compose.yml). Consolidated
# backend — CLAUDE.md §9: auth, ingestion, match, winprob, social, club,
# chat, notification, merged from 8 services into one image/container.
FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc libpq-dev curl \
    && rm -rf /var/lib/apt/lists/*

COPY shared/py-shared /shared/py-shared
RUN pip install --no-cache-dir -e /shared/py-shared

# Union of every merged service's dependencies, plus xgboost/numpy/minio
# for the real winprob model (training + serving) — see pyproject.toml.
RUN pip install --no-cache-dir \
        "fastapi>=0.115" "uvicorn[standard]>=0.30" \
        "sqlalchemy[asyncio]>=2.0" "asyncpg>=0.29" "alembic>=1.13" \
        "redis>=5.0" "motor>=3.6" "pydantic-settings>=2.5" \
        "passlib[bcrypt]>=1.7" "bcrypt<4.0" "PyJWT[crypto]>=2.9" "email-validator>=2.2" \
        "apscheduler>=3.10" "xgboost>=2.0" "numpy>=1.26" "minio>=7.2" "python-multipart>=0.0.9"

# `alembic`/`uvicorn` run as console-script entry points, so /app is not
# implicitly on sys.path the way it would be for `python script.py`.
ENV PYTHONPATH=/app

COPY services/api-service/app /app/app
COPY services/api-service/migrations /app/migrations
COPY services/api-service/entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh

# training/winprob runs inside this same image via docker-compose's
# `profiles: ["tools"]` winprob-train job, entrypoint overridden — see
# docker-compose.yml.
COPY training/winprob /app/training/winprob

EXPOSE 8000
ENTRYPOINT ["/app/entrypoint.sh"]
