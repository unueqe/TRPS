"""Storage in memory. Used until LR 4A introduces PostgreSQL."""

from booking.domain.models import Booking, RoomId, TimeRange


class InMemoryBookingRepository:
    """Storage in memory. Used until LR 4A introduces PostgreSQL."""

    def __init__(self) -> None:
        self._bookings: list[Booking] = []

    def add(self, booking: Booking) -> None:
        self._bookings.append(booking)

    def find_overlapping(self, room_id: RoomId, period: TimeRange) -> list[Booking]:
        return [
            existing
            for existing in self._bookings
            if existing.room_id == room_id and existing.period.overlaps(period)
        ]
