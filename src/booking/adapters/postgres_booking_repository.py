"""Adapter over a PostgreSQL connection. Implemented in LR 4A."""

from booking.domain.models import Booking, RoomId, TimeRange


class PostgresBookingRepository:
    """Adapter over a PostgreSQL connection. Implemented in LR 4A."""

    def __init__(self, connection: object) -> None:
        self._connection = connection

    def add(self, booking: Booking) -> None:
        raise NotImplementedError("To be implemented in LR 4A")

    def find_overlapping(self, room_id: RoomId, period: TimeRange) -> list[Booking]:
        raise NotImplementedError("To be implemented in LR 4A")
