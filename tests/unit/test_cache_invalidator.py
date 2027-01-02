"""Cache invalidation deletes every affected date and ignores foreign kinds."""

from datetime import UTC, date, datetime
from uuid import UUID

from booking.services.slot_query import SlotQuery
from booking.workers.cache_invalidator import CacheInvalidationHandler
from tests.doubles import MemoryCache

ROOM = "11111111-1111-1111-1111-111111111111"


async def test_single_day_payload_deletes_its_key() -> None:
    cache = MemoryCache()
    day = "2030-10-14"
    cache.values[f"slots:{ROOM}:{day}"] = []
    handler = CacheInvalidationHandler(cache)

    await handler.handle(
        "booking.created",
        {
            "starts_at": "2030-10-14T10:00:00+06:00",
            "ends_at": "2030-10-14T11:00:00+06:00",
            "room_id": ROOM,
        },
    )
    assert cache.deleted == [f"slots:{ROOM}:{day}"]
    assert cache.values == {}


async def test_overnight_booking_invalidates_both_dates() -> None:
    cache = MemoryCache()
    handler = CacheInvalidationHandler(cache)

    await handler.handle(
        "booking.withdrawn",
        {
            "starts_at": "2030-10-14T23:00:00+06:00",
            "ends_at": "2030-10-15T01:00:00+06:00",
            "room_id": ROOM,
        },
    )
    assert cache.deleted == [f"slots:{ROOM}:2030-10-14", f"slots:{ROOM}:2030-10-15"]


async def test_midnight_end_does_not_invalidate_the_next_date() -> None:
    cache = MemoryCache()
    handler = CacheInvalidationHandler(cache)

    await handler.handle(
        "booking.cancelled",
        {
            "starts_at": "2030-10-14T22:00:00+06:00",
            "ends_at": "2030-10-15T00:00:00+06:00",
            "room_id": ROOM,
        },
    )
    assert cache.deleted == [f"slots:{ROOM}:2030-10-14"]


async def test_unknown_kind_is_ignored() -> None:
    cache = MemoryCache()
    handler = CacheInvalidationHandler(cache)
    await handler.handle("booking.unknown", {"room_id": ROOM})
    assert cache.deleted == []


async def test_utc_payload_is_converted_to_venue_dates() -> None:
    cache = MemoryCache()
    handler = CacheInvalidationHandler(cache)
    # 17:00 UTC is 23:00 in Omsk; 19:00 UTC is 01:00 next day in Omsk.
    await handler.handle(
        "booking.created",
        {
            "starts_at": datetime(2030, 10, 14, 17, 0, tzinfo=UTC).isoformat(),
            "ends_at": datetime(2030, 10, 14, 19, 0, tzinfo=UTC).isoformat(),
            "room_id": ROOM,
        },
    )
    assert cache.deleted == [
        SlotQuery.cache_key(UUID(ROOM), date(2030, 10, 14)),
        SlotQuery.cache_key(UUID(ROOM), date(2030, 10, 15)),
    ]
