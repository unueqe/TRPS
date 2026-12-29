"""What the service needs from storage. Declared by the consumer."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from booking.domain.models import Booking, BookingId, MusicianId, RoomId, TimeRange
from booking.ports.booking_details import RoomDetails

type Position = tuple[datetime, UUID]


class BookingRepository(Protocol):
    async def owns_venue(self, actor: UUID, venue: UUID) -> bool: ...
    async def page(
        self, actor: UUID, venue: UUID | None, after: Position | None, limit: int
    ) -> list[tuple[Booking, RoomDetails]]: ...
    async def add(self, booking: Booking) -> None: ...
    async def find_overlapping(self, room_id: RoomId, period: TimeRange) -> list[Booking]: ...
    async def find_by_id(self, booking_id: BookingId) -> Booking | None: ...
    async def find_by_musician(self, musician_id: MusicianId, limit: int = 20) -> list[Booking]: ...
