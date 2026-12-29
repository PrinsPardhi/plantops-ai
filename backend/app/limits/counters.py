"""Counters that start again after a while. Rate limits and token budgets are built on them.

count = await counter.add("uploads:42", 1, window_seconds=60)
count.total         # uploads of user 42 in this minute
count.seconds_left  # until the counter starts again
"""

import logging
import math
import time
from dataclasses import dataclass
from typing import Protocol

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.config.settings import Settings

logger = logging.getLogger(__name__)

KEY_PREFIX = "plantops:count:"
# Without this pause, every request would wait for a Redis that does not answer.
REDIS_PAUSE_SECONDS = 30
MAX_MEMORY_KEYS = 10_000


@dataclass(frozen=True)
class Count:
    total: int
    seconds_left: int


class Counter(Protocol):
    async def add(self, key: str, amount: int, *, window_seconds: int) -> Count:
        """The window starts with the first call and is not extended by later ones."""
        ...

    async def reset(self, key: str) -> None: ...

    async def close(self) -> None: ...


class MemoryCounter:
    """Only knows the requests of this process, and forgets them when it restarts."""

    def __init__(self) -> None:
        self._entries: dict[str, tuple[int, float]] = {}

    async def add(self, key: str, amount: int, *, window_seconds: int) -> Count:
        now = time.monotonic()
        if len(self._entries) >= MAX_MEMORY_KEYS:
            self._entries = {k: entry for k, entry in self._entries.items() if entry[1] > now}
        total, ends_at = self._entries.get(key, (0, 0.0))
        if ends_at <= now:
            total, ends_at = 0, now + window_seconds
        self._entries[key] = (total + amount, ends_at)
        return Count(total + amount, math.ceil(ends_at - now))

    async def reset(self, key: str) -> None:
        self._entries.pop(key, None)

    async def close(self) -> None:
        self._entries.clear()


class RedisCounter:
    """Shared by all processes. If Redis fails, each process counts on its own.

    So a problem with Redis neither stops the application nor switches the limits off.
    """

    def __init__(self, url: str) -> None:
        self._redis = Redis.from_url(url, socket_connect_timeout=1, socket_timeout=1)
        self._fallback = MemoryCounter()
        self._paused_until = 0.0

    async def add(self, key: str, amount: int, *, window_seconds: int) -> Count:
        if time.monotonic() >= self._paused_until:
            try:
                # One transaction, so a counter can never stay behind without an end.
                async with self._redis.pipeline(transaction=True) as pipe:
                    pipe.incrby(KEY_PREFIX + key, amount)
                    pipe.expire(KEY_PREFIX + key, window_seconds, nx=True)
                    pipe.ttl(KEY_PREFIX + key)
                    total, _, seconds_left = await pipe.execute()
                return Count(int(total), max(int(seconds_left), 1))
            except (RedisError, OSError) as error:
                self._pause(error)
        return await self._fallback.add(key, amount, window_seconds=window_seconds)

    async def reset(self, key: str) -> None:
        await self._fallback.reset(key)
        if time.monotonic() >= self._paused_until:
            try:
                await self._redis.delete(KEY_PREFIX + key)
            except (RedisError, OSError) as error:
                self._pause(error)

    async def close(self) -> None:
        await self._redis.aclose()

    def _pause(self, error: Exception) -> None:
        self._paused_until = time.monotonic() + REDIS_PAUSE_SECONDS
        logger.warning(
            "Redis is not available. Limits are counted per process for now.",
            extra={"context": {"error": type(error).__name__}},
        )


def create_counter(settings: Settings) -> Counter:
    if settings.limits.store == "redis":
        return RedisCounter(settings.redis_dsn)
    return MemoryCounter()
