"""The create-booking scenario. Knows nothing about HTTP or SQL."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

import structlog

from booking.domain import rules
from booking.domain.errors import RoomAlreadyBooked
from booking.domain.events import BookingCreated, DomainEvent
from booking.domain.models import Booking, BookingRequest, PaymentInfo
from booking.domain.rules import WorkingHours
from booking.ports.clock import Clock, IdGenerator
from booking.ports.event_bus import EventBus
from booking.ports.repository import BookingRepository


@dataclass(frozen=True, slots=True)
class BookingPolicy:
    """Limits for booking a room."""

    working_hours: WorkingHours
    max_duration: timedelta


PolicyFor = Callable[[str], BookingPolicy]


class BookingService:
    """Creates bookings. Knows nothing about HTTP or SQL."""

    def __init__(
        self,
        repository: BookingRepository,
        clock: Clock,
        ids: IdGenerator,
        events: EventBus,
        policy_for: PolicyFor,
    ) -> None:
        self._repository = repository
        self._clock = clock
        self._ids = ids
        self._events = events
        self._policy_for = policy_for

    async def create(
        self, request: BookingRequest, *, payment: PaymentInfo | None = None
    ) -> Booking:
        policy = self._policy_for(request.room_id)
        now = self._clock.now()

        rules.require_valid_period(request)
        rules.require_within_working_hours(request, policy.working_hours)
        rules.require_duration_at_most(request, policy.max_duration)
        rules.require_not_in_past(request, now)

        conflicts = await self._repository.find_overlapping(request.room_id, request.period)
        if conflicts:
            raise RoomAlreadyBooked(f"room {request.room_id} is taken")

        booking = Booking(
            id=self._ids.next_id(),
            room_id=request.room_id,
            musician_id=request.musician_id,
            period=request.period,
            payment=payment,
        )
        await self._repository.add(booking)
        await self._events.publish(
            BookingCreated(
                event_id=DomainEvent.new_id(),
                occurred_at=self._clock.now(),
                booking_id=booking.id,
                room_id=booking.room_id,
                musician_id=booking.musician_id,
                starts_at=booking.period.starts_at,
                ends_at=booking.period.ends_at,
            )
        )

        structlog.get_logger().info(
            "booking_created",
            booking_id=booking.id,
            room_id=booking.room_id,
        )
        return booking
