from typing import NamedTuple, Protocol
from uuid import UUID

from booking.domain.models import Booking, BookingId, MusicianId, RoomId
from booking.domain.pricing import Tariff


class RoomDetails(NamedTuple):
    name: str
    contact: str | None


class BookingDetails(Protocol):
    async def room(self, room: RoomId, *, active: bool) -> RoomDetails: ...
    async def tariffs(self, room: RoomId, weekday: int) -> list[Tariff]: ...
    async def lock_key(self, musician: MusicianId, key: UUID) -> tuple[str, BookingId] | None: ...
    async def remember(self, booking: Booking, key: UUID, fingerprint: str) -> None: ...
