# Build context is the repo root (see docker-compose.yml).
FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
        curl \
    && rm -rf /var/lib/apt/lists/*

COPY shared/py-shared /shared/py-shared
RUN pip install --no-cache-dir -e /shared/py-shared

RUN pip install --no-cache-dir \
        "fastapi>=0.115" "uvicorn[standard]>=0.30" \
        "motor>=3.6" "redis>=5.0" "pydantic-settings>=2.5"

# `uvicorn` runs as a console-script entry point, so /app is not
# implicitly on sys.path the way it would be for `python script.py`.
ENV PYTHONPATH=/app

COPY services/chat-service/app /app/app
COPY services/chat-service/entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh

EXPOSE 8000
ENTRYPOINT ["/app/entrypoint.sh"]
