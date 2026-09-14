# Build context is the repo root (see docker-compose.yml).
FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc libpq-dev curl \
    && rm -rf /var/lib/apt/lists/*

COPY shared/py-shared /shared/py-shared
RUN pip install --no-cache-dir -e /shared/py-shared

# sentence-transformers pulls in torch (CPU) for both the MiniLM embedding
# model and the cross-encoder re-ranker — CLAUDE.md §7. Heavier image than
# the other services, but no different in kind.
RUN pip install --no-cache-dir \
        "fastapi>=0.115" "uvicorn[standard]>=0.30" \
        "sqlalchemy[asyncio]>=2.0" "asyncpg>=0.29" "alembic>=1.13" \
        "redis>=5.0" "pydantic-settings>=2.5" \
        "pgvector>=0.3" "sentence-transformers>=3.0" "anthropic>=0.34"

# `alembic`/`uvicorn` run as console-script entry points, so /app is not
# implicitly on sys.path the way it would be for `python script.py`.
ENV PYTHONPATH=/app

COPY services/chatbot-service/app /app/app
COPY services/chatbot-service/alembic /app/alembic
COPY services/chatbot-service/alembic.ini /app/alembic.ini
COPY services/chatbot-service/entrypoint.sh /app/entrypoint.sh
COPY services/chatbot-service/kb-content /app/kb-content
COPY services/chatbot-service/eval /app/eval
RUN chmod +x /app/entrypoint.sh

# training/ scripts run inside this same image via docker-compose's
# `profiles: ["tools"]` one-off jobs (chatbot-kb-ingest, chatbot-eval),
# entrypoint overridden per-job — see docker-compose.yml.
COPY training/chatbot-kb-ingest /app/training/chatbot-kb-ingest
COPY training/chatbot-eval /app/training/chatbot-eval

EXPOSE 8000
ENTRYPOINT ["/app/entrypoint.sh"]
