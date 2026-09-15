import redis.asyncio as redis

from app.shared_config import make_redis_client

redis_client: redis.Redis = make_redis_client()
