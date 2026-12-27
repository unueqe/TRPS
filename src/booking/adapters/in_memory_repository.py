"""Storage in memory. Used for scenario tests without a database."""

from booking.domain.models import Booking, BookingId, MusicianId, RoomId, TimeRange


class InMemoryBookingRepository:
    """Storage in memory. Used for scenario tests without a database."""

    def __init__(self) -> None:
        self._bookings: list[Booking] = []

    async def add(self, booking: Booking) -> None:
        self._bookings.append(booking)

    async def find_overlapping(self, room_id: RoomId, period: TimeRange) -> list[Booking]:
        return [
            existing
            for existing in self._bookings
            if existing.room_id == room_id and existing.period.overlaps(period)
        ]

    async def find_by_id(self, booking_id: BookingId) -> Booking | None:
        return next((booking for booking in self._bookings if booking.id == booking_id), None)

    async def find_by_musician(self, musician_id: MusicianId, limit: int = 20) -> list[Booking]:
        own = [booking for booking in self._bookings if booking.musician_id == musician_id]
        own.sort(key=lambda booking: booking.period.starts_at, reverse=True)
        return own[:limit]
