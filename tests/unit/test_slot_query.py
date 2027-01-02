"""Cache-aside slot listing: hit, miss, corrupt entry and zero TTL."""

from datetime import date, datetime, time
from decimal import Decimal
from typing import cast
from uuid import UUID

from booking.domain.models import TimeRange
from booking.domain.pricing import Tariff
from booking.ports.catalog import Catalog
from booking.services.reservations import VENUE_TIME
from booking.services.slot_query import SlotQuery
from tests.doubles import MemoryCache

DAY = date(2030, 10, 14)
ROOM = UUID("11111111-1111-1111-1111-111111111111")


class FakeCatalog:
    def __init__(self) -> None:
        self.calls = 0
        self.busy: list[TimeRange] = []

    async def schedule(
        self, room: UUID, start: datetime, end: datetime
    ) -> tuple[list[Tariff], list[TimeRange]]:
        self.calls += 1
        return [Tariff(time(8), time(22), Decimal("500"))], self.busy


def _query(cache: MemoryCache, ttl: int = 5) -> tuple[SlotQuery, FakeCatalog]:
    catalog = FakeCatalog()
    return SlotQuery(cast(Catalog, catalog), cache, ttl), catalog


async def test_miss_reads_catalog_and_populates_cache() -> None:
    cache = MemoryCache()
    query, catalog = _query(cache)
    result = await query.on(ROOM, DAY)

    assert catalog.calls == 1
    assert [slot.available for slot in result] == [True]
    key = SlotQuery.cache_key(ROOM, DAY)
    assert key == f"slots:{ROOM}:2030-10-14"
    assert cache.ttls[key] == 5
    assert cache.values[key][0]["starts_at"].startswith("2030-10-14T08:00:00")


async def test_hit_does_not_read_catalog() -> None:
    cache = MemoryCache()
    query, catalog = _query(cache)
    first = await query.on(ROOM, DAY)
    second = await query.on(ROOM, DAY)

    assert catalog.calls == 1
    assert second == first


async def test_corrupt_entry_is_a_miss() -> None:
    cache = MemoryCache()
    key = SlotQuery.cache_key(ROOM, DAY)
    cache.values[key] = [{"bad": "entry"}]
    query, catalog = _query(cache)

    result = await query.on(ROOM, DAY)
    assert catalog.calls == 1
    assert [slot.available for slot in result] == [True]
    assert cache.values[key][0]["available"] is True


async def test_non_json_entry_is_a_miss() -> None:
    cache = MemoryCache()
    key = SlotQuery.cache_key(ROOM, DAY)
    cache.values[key] = 42
    query, catalog = _query(cache)

    assert [slot.available for slot in await query.on(ROOM, DAY)] == [True]
    assert catalog.calls == 1


async def test_zero_ttl_disables_writes() -> None:
    cache = MemoryCache()
    query, catalog = _query(cache, ttl=0)
    await query.on(ROOM, DAY)
    await query.on(ROOM, DAY)

    assert catalog.calls == 2
    assert cache.values == {}


async def test_busy_interval_is_reflected_in_slots() -> None:
    cache = MemoryCache()
    query, catalog = _query(cache)
    catalog.busy = [
        TimeRange(
            datetime.combine(DAY, time(10), VENUE_TIME),
            datetime.combine(DAY, time(11), VENUE_TIME),
        )
    ]
    result = await query.on(ROOM, DAY)
    assert [(s.starts_at.hour, s.ends_at.hour, s.available) for s in result] == [
        (8, 10, True),
        (10, 11, False),
        (11, 22, True),
    ]
    assert isinstance(cache.values[SlotQuery.cache_key(ROOM, DAY)], list)
