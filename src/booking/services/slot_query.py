"""Slot list with availability through cache-aside."""

import json
from datetime import date
from typing import Any
from uuid import UUID

import structlog
from pydantic import ValidationError

from booking.ports.cache import Cache
from booking.ports.catalog import Catalog
from booking.services.catalog import Slot, slots


class SlotQuery:
    """Room slot list with availability. Cached per ADR-0005: TTL 5 seconds."""

    def __init__(self, catalog: Catalog, cache: Cache, ttl_seconds: int) -> None:
        self._catalog = catalog
        self._cache = cache
        self._ttl = ttl_seconds

    @staticmethod
    def cache_key(room: UUID, day: date) -> str:
        return f"slots:{room}:{day.isoformat()}"

    async def on(self, room: UUID, day: date) -> list[Slot]:
        key = self.cache_key(room, day)
        cached: Any = await self._cache.get(key)
        if cached is not None:
            try:
                result = [Slot.model_validate(item) for item in cached]
            except (TypeError, ValidationError, json.JSONDecodeError):
                # A corrupt cache entry is a miss, not a request failure.
                structlog.get_logger().warning("cache_entry_invalid", key=key)
            else:
                structlog.get_logger().debug("cache_hit", key=key)
                return result

        structlog.get_logger().debug("cache_miss", key=key)
        result = await slots(self._catalog, room, day)
        if self._ttl > 0:
            await self._cache.set(
                key, [slot.model_dump(mode="json") for slot in result], ttl=self._ttl
            )
        return result
