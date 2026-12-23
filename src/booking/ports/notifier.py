"""Outbound notification interface."""

from typing import Protocol

from booking.domain.models import BookingId, MusicianId


class Notifier(Protocol):
    def booking_created(
        self, musician_id: MusicianId, booking_id: BookingId
    ) -> None: ...
