# Build context is the repo root (see infra/docker-compose.yml) so this
# Dockerfile can pull in shared/py-shared — CLAUDE.md §2 "Shared library".
FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc libpq-dev curl \
    && rm -rf /var/lib/apt/lists/*

COPY shared/py-shared /shared/py-shared
RUN pip install --no-cache-dir -e /shared/py-shared

RUN pip install --no-cache-dir \
        "fastapi>=0.115" "uvicorn[standard]>=0.30" \
        "sqlalchemy[asyncio]>=2.0" "asyncpg>=0.29" "alembic>=1.13" \
        "passlib[bcrypt]>=1.7" "bcrypt<4.0" "PyJWT[crypto]>=2.9" \
        "pydantic-settings>=2.5" "email-validator>=2.2"

# `alembic`/`uvicorn` run as console-script entry points, so /app is not
# implicitly on sys.path the way it would be for `python script.py`.
ENV PYTHONPATH=/app

COPY services/auth-service/app /app/app
COPY services/auth-service/alembic /app/alembic
COPY services/auth-service/alembic.ini /app/alembic.ini
COPY services/auth-service/entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh

EXPOSE 8000
ENTRYPOINT ["/app/entrypoint.sh"]
