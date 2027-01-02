"""Cache-aside slot listing: hit, miss, TTL, invalidation and cache failure."""

from datetime import date, datetime
from uuid import UUID

import asyncpg
import pytest
from httpx import AsyncClient
from redis.asyncio import Redis

from booking.adapters.rabbitmq_publisher import RabbitMqEventBus
from booking.adapters.valkey_cache import ValkeyCache
from booking.config import Settings
from booking.domain.events import BookingCreated
from booking.domain.models import Actor, BookingId, MusicianId, RoomId
from booking.services.reservations import VENUE_TIME
from booking.services.slot_query import SlotQuery
from booking.workers.cache_invalidator import CacheInvalidationHandler
from tests.integration.helpers import wait_until
from tests.support import future_day, future_slot

pytestmark = pytest.mark.integration

VENUE = "dddddddd-dddd-dddd-dddd-ddddddddddd1"
ROOM = "11111111-1111-1111-1111-111111111111"
OWNER = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1")
ALICE = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1")


async def test_slots_are_served_from_cache_with_ttl(
    api: AsyncClient,
    settings: Settings,
    seeded: asyncpg.Connection,
    cache: ValkeyCache,
    valkey: Redis,
) -> None:
    settings.slots_cache_ttl_seconds = 5
    day = future_day()
    url = f"rooms/{ROOM}/slots?date={day}"
    key = SlotQuery.cache_key(UUID(ROOM), date.fromisoformat(day))

    first = await api.get(url)
    assert first.status_code == 200
    assert await cache.get(key) is not None
    ttl = await valkey.ttl(key)
    assert 0 < ttl <= 5

    # A cache hit must not read the database: hide the venue after the miss.
    await seeded.execute("UPDATE venues SET status='pending' WHERE id=$1", VENUE)
    second = await api.get(url)
    assert second.status_code == 200
    assert second.json() == first.json()

    await valkey.delete(key)
    assert (await api.get(url)).status_code == 404


async def test_cache_entry_expires_after_ttl(
    api: AsyncClient,
    settings: Settings,
    valkey: Redis,
) -> None:
    settings.slots_cache_ttl_seconds = 1
    day = future_day()
    url = f"rooms/{ROOM}/slots?date={day}"
    key = SlotQuery.cache_key(UUID(ROOM), date.fromisoformat(day))
    assert (await api.get(url)).status_code == 200
    assert await valkey.exists(key) == 1

    async def expired() -> bool:
        return not await valkey.exists(key)

    await wait_until(expired, timeout=3.0)
    assert (await api.get(url)).status_code == 200
    assert await valkey.exists(key) == 1


async def test_cache_invalidated_after_create_cancel_and_withdraw(
    api: AsyncClient,
    actors: list[Actor],
    settings: Settings,
    cache: ValkeyCache,
    cache_invalidation: None,
) -> None:
    settings.slots_cache_ttl_seconds = 5
    day = future_day(days=5)
    url = f"rooms/{ROOM}/slots?date={day}"
    key = SlotQuery.cache_key(UUID(ROOM), date.fromisoformat(day))
    actors.append(Actor(ALICE, "musician"))

    assert [s["available"] for s in (await api.get(url)).json()] == [True]
    assert await cache.get(key) is not None

    created = await api.post(
        "bookings",
        json={"room_id": ROOM, **future_slot(days=5, hour=10, duration_hours=1)},
    )
    assert created.status_code == 201

    async def dropped() -> bool:
        return await cache.get(key) is None

    await wait_until(dropped, timeout=3.0)
    assert [s["available"] for s in (await api.get(url)).json()] == [True, False, True]
    assert await cache.get(key) is not None

    cancelled = await api.post(f"bookings/{created.json()['id']}/cancellation")
    assert cancelled.status_code == 200
    await wait_until(dropped, timeout=3.0)
    assert [s["available"] for s in (await api.get(url)).json()] == [True]
    assert await cache.get(key) is not None

    withdrawn_payload = {
        "room_id": ROOM,
        **future_slot(days=5, hour=12, duration_hours=1),
    }
    second = await api.post("bookings", json=withdrawn_payload)
    assert second.status_code == 201
    await wait_until(dropped, timeout=3.0)
    assert [s["available"] for s in (await api.get(url)).json()] == [True, False, True]
    assert await cache.get(key) is not None

    actors[:] = [Actor(OWNER, "owner")]
    withdrawn = await api.post(
        f"bookings/{second.json()['id']}/cancellation", json={"reason": "ремонт"}
    )
    assert withdrawn.status_code == 200
    await wait_until(dropped, timeout=3.0)
    assert [s["available"] for s in (await api.get(url)).json()] == [True]


async def test_invalidation_covers_all_dates_of_an_overnight_event(
    settings: Settings,
    cache: ValkeyCache,
    broker: object,
    cache_invalidation: None,
) -> None:
    room = UUID(ROOM)
    first = SlotQuery.cache_key(room, date(2030, 10, 14))
    second = SlotQuery.cache_key(room, date(2030, 10, 15))
    await cache.set(first, [], ttl=60)
    await cache.set(second, [], ttl=60)
    starts_at = datetime(2030, 10, 14, 23, tzinfo=VENUE_TIME)
    event = BookingCreated(
        event_id="overnight-1",
        occurred_at=starts_at,
        booking_id=BookingId("00000000-0000-0000-0000-000000000001"),
        room_id=RoomId(ROOM),
        musician_id=MusicianId(str(ALICE)),
        starts_at=starts_at,
        ends_at=datetime(2030, 10, 15, 1, tzinfo=VENUE_TIME),
    )
    bus = RabbitMqEventBus(str(settings.broker_url))
    try:
        await bus.publish(event)

        async def dropped() -> bool:
            return await cache.get(first) is None and await cache.get(second) is None

        await wait_until(dropped, timeout=3.0)
    finally:
        await bus.close()


async def test_invalidation_handler_is_idempotent(
    cache: ValkeyCache, cache_invalidation: None
) -> None:
    room = UUID(ROOM)
    key = SlotQuery.cache_key(room, date(2030, 10, 14))
    payload = {
        "room_id": ROOM,
        "starts_at": "2030-10-14T10:00:00+06:00",
        "ends_at": "2030-10-14T11:00:00+06:00",
    }
    handler = CacheInvalidationHandler(cache)
    await cache.set(key, [], ttl=60)
    await handler.handle("booking.created", payload)
    await cache.set(key, [], ttl=60)
    await handler.handle("booking.created", payload)
    assert await cache.get(key) is None


async def test_slot_list_works_without_cache(
    api: AsyncClient,
    settings: Settings,
    test_app: object,
) -> None:
    settings.slots_cache_ttl_seconds = 5
    day = future_day()
    url = f"rooms/{ROOM}/slots?date={day}"
    broken = Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.1, socket_timeout=0.1)
    original = test_app.state.cache  # type: ignore[attr-defined]
    test_app.state.cache = ValkeyCache(broken)  # type: ignore[attr-defined]
    try:
        response = await api.get(url)
        assert response.status_code == 200
        assert len(response.json()) > 0
    finally:
        test_app.state.cache = original  # type: ignore[attr-defined]
        await broken.aclose()
