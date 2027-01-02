"""Cache invalidation handler. Idempotent by nature: deleting twice is the same."""

from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from booking.ports.cache import Cache
from booking.services.reservations import VENUE_TIME
from booking.services.slot_query import SlotQuery

# Every kind of event that changes room availability.
CACHE_INVALIDATION_BINDINGS = [
    "booking.created",
    "booking.cancelled",
    "booking.withdrawn",
]


def _moment(value: Any) -> datetime:
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=VENUE_TIME)
    return parsed.astimezone(VENUE_TIME)


def _days_covered(starts_at: Any, ends_at: Any) -> list[date]:
    """Every venue-local date the half-open interval touches.

    A booking from 23:00 to 01:00 changes availability on two dates. An interval
    ending exactly at midnight does not occupy the following date.
    """
    start = _moment(starts_at)
    end = _moment(ends_at)
    first = start.date()
    if end <= start:
        return [first]
    last_moment = end - timedelta(microseconds=1)
    last = last_moment.date()
    return [first + timedelta(days=offset) for offset in range((last - first).days + 1)]


class CacheInvalidationHandler:
    def __init__(self, cache: Cache) -> None:
        self._cache = cache

    async def handle(self, routing_key: str, payload: dict[str, Any]) -> None:
        # Defence in depth: the queue is bound to exactly these keys.
        if routing_key not in CACHE_INVALIDATION_BINDINGS:
            return

        # A booking that starts in the evening may cover two dates.
        days = _days_covered(payload["starts_at"], payload["ends_at"])
        room = UUID(str(payload["room_id"]))
        await self._cache.delete(*[SlotQuery.cache_key(room, day) for day in days])
