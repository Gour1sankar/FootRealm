"""Redis token-bucket rate limiting, keyed by user_id — CLAUDE.md §7 "Rate
limiting (chatbot-specific)": in addition to nginx's IP-based limits,
chatbot-service enforces its own per-user quota since LLM calls have real
per-query cost. Two independent counters (per-minute, per-day) so a burst
doesn't quietly exhaust the whole day's budget and vice versa.
POST /chatbot/query is never anonymous (always requires a verified JWT), so
this can't be bypassed by rotating IPs."""
from __future__ import annotations

from dataclasses import dataclass

from app.config import settings
from app.redis_client import redis_client


@dataclass
class RateLimitResult:
    allowed: bool
    retry_after_seconds: int = 0


async def check_and_increment(user_id: str) -> RateLimitResult:
    minute_key = f"chatbot:ratelimit:{user_id}:minute"
    day_key = f"chatbot:ratelimit:{user_id}:day"

    minute_count = await redis_client.incr(minute_key)
    if minute_count == 1:
        await redis_client.expire(minute_key, 60)

    day_count = await redis_client.incr(day_key)
    if day_count == 1:
        await redis_client.expire(day_key, 86400)

    if minute_count > settings.chatbot_rate_limit_per_minute:
        ttl = await redis_client.ttl(minute_key)
        return RateLimitResult(allowed=False, retry_after_seconds=max(ttl, 1))

    if day_count > settings.chatbot_rate_limit_per_day:
        ttl = await redis_client.ttl(day_key)
        return RateLimitResult(allowed=False, retry_after_seconds=max(ttl, 1))

    return RateLimitResult(allowed=True)
