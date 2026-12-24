"""What the service needs from storage. Declared by the consumer."""

from typing import Protocol

from booking.domain.models import Booking, RoomId, TimeRange


class BookingRepository(Protocol):
    def add(self, booking: Booking) -> None: ...
    def find_overlapping(self, room_id: RoomId, period: TimeRange) -> list[Booking]: ...
