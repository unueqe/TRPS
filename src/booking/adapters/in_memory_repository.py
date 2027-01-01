"""Storage in memory. Used for scenario tests without a database."""

from uuid import UUID

from booking.domain.models import Booking, BookingId, MusicianId, RoomId, TimeRange
from booking.ports.booking_details import RoomDetails
from booking.ports.repository import Position


class InMemoryBookingRepository:
    """Storage in memory. Used for scenario tests without a database."""

    def __init__(self) -> None:
        self._bookings: list[Booking] = []
        self.owners: dict[UUID, UUID] = {}
        self.venues: dict[RoomId, UUID] = {}

    async def lock(self, booking_id: BookingId) -> Booking | None:
        return await self.find_by_id(booking_id)

    async def owns_room(self, actor: UUID, room: RoomId) -> bool:
        venue = self.venues.get(room)
        return venue is not None and await self.owns_venue(actor, venue)

    async def save_payment(self, booking: Booking) -> None:
        index = next(i for i, b in enumerate(self._bookings) if b.id == booking.id)
        self._bookings[index] = booking

    async def save_cancellation(self, booking: Booking) -> None:
        index = next(i for i, b in enumerate(self._bookings) if b.id == booking.id)
        self._bookings[index] = booking

    async def owns_venue(self, actor: UUID, venue: UUID) -> bool:
        return self.owners.get(venue) == actor

    async def page(
        self, actor: UUID, venue: UUID | None, after: Position | None, limit: int
    ) -> list[tuple[Booking, RoomDetails]]:
        def position(b: Booking) -> Position:
            return b.period.starts_at, UUID(b.id)

        if venue is None:
            visible = [b for b in self._bookings if b.musician_id == str(actor)]
        elif await self.owns_venue(actor, venue):
            visible = [b for b in self._bookings if self.venues.get(b.room_id) == venue]
        else:
            return []
        ordered = sorted(visible, key=position)
        return [
            (b, RoomDetails("Studio", None))
            for b in ordered
            if after is None or position(b) > after
        ][:limit]

    async def add(self, booking: Booking) -> None:
        self._bookings.append(booking)

    async def find_overlapping(self, room_id: RoomId, period: TimeRange) -> list[Booking]:
        return [
            existing
            for existing in self._bookings
            if existing.room_id == room_id
            and existing.status in ("created", "paid")
            and existing.period.overlaps(period)
        ]

    async def find_by_id(self, booking_id: BookingId) -> Booking | None:
        return next((booking for booking in self._bookings if booking.id == booking_id), None)

    async def find_by_musician(self, musician_id: MusicianId, limit: int = 20) -> list[Booking]:
        own = [booking for booking in self._bookings if booking.musician_id == musician_id]
        own.sort(key=lambda booking: booking.period.starts_at, reverse=True)
        return own[:limit]
