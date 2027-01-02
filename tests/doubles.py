"""Hand-written test doubles. Conformance to the protocols is checked by mypy."""

from datetime import datetime
from typing import Any

from booking.domain.events import DomainEvent
from booking.domain.models import BookingId


class FixedClock:
    """Stub: returns the moment given to it."""

    def __init__(self, moment: datetime) -> None:
        self._moment = moment

    def now(self) -> datetime:
        return self._moment


class SequentialIds:
    """Stub: predictable identifiers b-1, b-2, …"""

    def __init__(self) -> None:
        self._counter = 0

    def next_id(self) -> BookingId:
        self._counter += 1
        return BookingId(f"b-{self._counter}")


class SpyEventBus:
    """Spy: records published events so that the test can assert on them."""

    def __init__(self) -> None:
        self.events: list[DomainEvent] = []

    async def publish(self, event: DomainEvent) -> None:
        self.events.append(event)


class FailingEventBus:
    """Stub for the failure path: publishing blows up."""

    async def publish(self, event: DomainEvent) -> None:
        raise RuntimeError("event bus is down")


class MemoryCache:
    """In-memory cache with observable calls and TTLs."""

    def __init__(self) -> None:
        self.values: dict[str, Any] = {}
        self.ttls: dict[str, int] = {}
        self.deleted: list[str] = []

    async def get(self, key: str) -> Any | None:
        return self.values.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.values[key] = value
        self.ttls[key] = ttl

    async def delete(self, *keys: str) -> None:
        self.deleted.extend(keys)
        for key in keys:
            self.values.pop(key, None)
