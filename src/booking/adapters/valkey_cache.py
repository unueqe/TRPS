"""Cache over Valkey. A cache failure is a miss, not a request failure."""

import json
from typing import Any

import structlog
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as CacheConnectionError
from redis.exceptions import TimeoutError as CacheTimeoutError

_FAILURES = (CacheConnectionError, CacheTimeoutError)


class ValkeyCache:
    def __init__(self, client: Redis) -> None:
        self._client = client

    async def get(self, key: str) -> Any | None:
        try:
            raw = await self._client.get(key)
            return json.loads(raw) if raw else None
        except _FAILURES as error:
            structlog.get_logger().warning("cache_unavailable", op="get", error=str(error))
            return None  # a miss, not a request failure
        except (ValueError, UnicodeDecodeError) as error:
            # A corrupt entry is a miss too: the database remains the source.
            structlog.get_logger().warning("cache_entry_invalid", key=key, error=str(error))
            return None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        try:
            await self._client.set(key, json.dumps(value), ex=ttl)
        except _FAILURES as error:
            structlog.get_logger().warning("cache_unavailable", op="set", error=str(error))

    async def delete(self, *keys: str) -> None:
        try:
            await self._client.delete(*keys)
        except _FAILURES as error:
            # A failed invalidation leaves the discrepancy until TTL expiry,
            # the price recorded in ADR-0005.
            structlog.get_logger().warning("cache_invalidation_failed", keys=keys, error=str(error))
