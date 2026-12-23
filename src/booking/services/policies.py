"""Booking limits: the strategy table."""

from datetime import time, timedelta

from booking.domain.rules import WorkingHours
from booking.services.booking_service import BookingPolicy

# Unified policy for all rooms in the current domain.
DEFAULT_POLICY = BookingPolicy(
    working_hours=WorkingHours(opens_at=time(8, 0), closes_at=time(22, 0)),
    max_duration=timedelta(hours=8),
)

# Strategy table: currently contains only one entry.
# Later, when room-specific rules may be introduced, additional policies
# may be added here without changing BookingService.
_POLICY_BY_KIND: dict[str, BookingPolicy] = {
    "default": DEFAULT_POLICY,
}


def policy_for(room_id: str) -> BookingPolicy:
    """Return the policy for the given room.

    Currently returns the default policy for all rooms.
    """
    return _POLICY_BY_KIND["default"]
