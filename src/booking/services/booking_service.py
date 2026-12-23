"""The create-booking scenario. Knows nothing about HTTP or SQL."""

from dataclasses import dataclass
from datetime import timedelta

import structlog

from booking.domain import rules
from booking.domain.errors import RoomAlreadyBooked
from booking.domain.models import Booking, BookingRequest
from booking.domain.rules import WorkingHours
from booking.ports.clock import Clock, IdGenerator
from booking.ports.notifier import Notifier
from booking.ports.repository import BookingRepository


@dataclass(frozen=True, slots=True)
class BookingPolicy:
    """Limits for booking a room."""

    working_hours: WorkingHours
    max_duration: timedelta


class BookingService:
    """Creates bookings. Knows nothing about HTTP or SQL."""

    def __init__(
        self,
        repository: BookingRepository,
        clock: Clock,
        ids: IdGenerator,
        notifier: Notifier,
    ) -> None:
        self._repository = repository
        self._clock = clock
        self._ids = ids
        self._notifier = notifier
        self._policy = BookingPolicy(
            working_hours=WorkingHours(),
            max_duration=timedelta(hours=8),
        )

    def create(self, request: BookingRequest) -> Booking:
        now = self._clock.now()

        rules.require_valid_period(request)
        rules.require_within_working_hours(request, self._policy.working_hours)
        rules.require_duration_at_most(request, self._policy.max_duration)
        rules.require_not_in_past(request, now)

        conflicts = self._repository.find_overlapping(request.room_id, request.period)
        if conflicts:
            raise RoomAlreadyBooked(f"room {request.room_id} is taken")

        booking = Booking(
            id=self._ids.next_id(),
            room_id=request.room_id,
            musician_id=request.musician_id,
            period=request.period,
        )
        self._repository.add(booking)
        self._notifier.booking_created(booking.musician_id, booking.id)

        structlog.get_logger().info(
            "booking_created",
            booking_id=booking.id,
            room_id=booking.room_id,
        )
        return booking
