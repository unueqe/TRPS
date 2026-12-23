"""Writes a structured event. Replaced by a real channel in LR 6A."""

import structlog

from booking.domain.models import BookingId, MusicianId


class LoggingNotifier:
    """Writes a structured event. Replaced by a real channel in LR 6A."""

    def booking_created(
        self, musician_id: MusicianId, booking_id: BookingId
    ) -> None:
        structlog.get_logger().info(
            "booking_created_notified",
            musician_id=musician_id,
            booking_id=booking_id,
        )
