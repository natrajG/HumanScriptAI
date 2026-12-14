"""Redis helpers: JSON cache, sliding-window rate limiting."""

from __future__ import annotations

import json
import time
from collections.abc import Awaitable, Callable
from typing import Any

import redis.asyncio as aioredis

from app.core.config import settings

_redis: aioredis.Redis | None = None


def get_redis() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(settings.redis_url, decode_responses=True)
    return _redis


def reset_redis() -> None:
    global _redis
    _redis = None


async def cached_json(key: str, ttl: int, producer: Callable[[], Awaitable[Any]]) -> Any:
    r = get_redis()
    try:
        hit = await r.get(f"cache:{key}")
        if hit is not None:
            return json.loads(hit)
    except Exception:  # noqa: BLE001 - cache is best-effort
        hit = None
    value = await producer()
    try:
        await r.set(f"cache:{key}", json.dumps(value, default=str), ex=ttl)
    except Exception:  # noqa: BLE001
        pass
    return value


async def rate_limit_hit(bucket: str, limit: int, window_s: int = 60) -> tuple[bool, int]:
    """Returns (allowed, remaining). Fixed window counter; fails open if Redis is down."""
    r = get_redis()
    window = int(time.time() // window_s)
    key = f"rl:{bucket}:{window}"
    try:
        pipe = r.pipeline()
        pipe.incr(key)
        pipe.expire(key, window_s + 5)
        count, _ = await pipe.execute()
    except Exception:  # noqa: BLE001
        return True, limit
    return count <= limit, max(0, limit - count)
