"""
Redis client.

Provides a shared, lazily-initialized async Redis client for application
code that needs Redis directly (e.g. caching, rate limiting, pub/sub —
added in later phases as needed). This is independent of Celery's own
broker/result-backend connections in app/workers/celery_app.py; Celery
manages those internally.
"""

import logging

from redis.asyncio import Redis

from app.config import settings

logger = logging.getLogger(__name__)

# A single shared client, created once per process. `redis.asyncio.Redis`
# manages its own connection pool internally, so this is safe to reuse
# across requests/tasks without manual pooling.
redis_client: Redis = Redis.from_url(
    settings.redis_url,
    decode_responses=True,
)


async def check_redis_connection() -> bool:
    """
    Lightweight connectivity check used by the health endpoint and by
    startup logging. Returns True if PING succeeds.
    """
    try:
        return bool(await redis_client.ping())
    except Exception:
        logger.exception("Redis connectivity check failed")
        return False


async def close_redis_connection() -> None:
    """Called on application shutdown to release the connection pool cleanly."""
    await redis_client.aclose()
