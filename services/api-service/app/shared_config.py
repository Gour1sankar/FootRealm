"""Settings genuinely shared by every module in this merged service —
CLAUDE.md §9 "api-service" consolidation. Each module's own `config.py`
keeps only its module-specific fields (with an `env_prefix` so e.g. auth's
`DATABASE_URL` and match's `DATABASE_URL` don't collide now that they live
in the same process/env — see `AUTH_DATABASE_URL`/`MATCH_DATABASE_URL`/etc.
in docker-compose.yml). `JWKS_URL`/`JWKS_CACHE_TTL_SECONDS` aren't here —
`footrealm_shared.jwt.JWTSettings` already reads those independently."""
import redis.asyncio as redis
from pydantic_settings import BaseSettings, SettingsConfigDict


class SharedSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    redis_url: str
    frontend_origin: str = "http://localhost:5173"


shared_settings = SharedSettings()

# Every module's own redis_client.py should build its client through this
# factory rather than calling redis.from_url(...) directly. redis-py 8.x's
# newer "maintenance notifications" feature silently defaults the client's
# effective socket timeout to 5s (confirmed via
# connection_pool.connection_kwargs["orig_socket_timeout"]). Every stream
# consumer (match/chat/notification/winprob) calls
# xreadgroup(..., block=5000) — a 5s client timeout racing a 5000ms server
# block is a race the client loses almost every cycle when no new event
# happens to arrive in that exact window, throwing a spurious
# redis.exceptions.TimeoutError instead of the empty-response XREADGROUP
# would otherwise return. socket_timeout must stay comfortably above the
# longest block= duration used anywhere in this codebase.
_BLOCKING_READ_TIMEOUT_SECONDS = 15


def make_redis_client(url: str | None = None) -> redis.Redis:
    return redis.from_url(
        url or shared_settings.redis_url,
        decode_responses=True,
        socket_timeout=_BLOCKING_READ_TIMEOUT_SECONDS,
        socket_connect_timeout=_BLOCKING_READ_TIMEOUT_SECONDS,
    )
