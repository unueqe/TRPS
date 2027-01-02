"""Price, create and retrieve bookings in the caller's transaction."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from hashlib import sha256
from uuid import UUID
from zoneinfo import ZoneInfo

import structlog

from booking.domain.errors import (
    AccessDenied,
    BookingNotFound,
    CancellationReasonRequired,
    IdempotencyKeyReused,
    InvalidPeriod,
    StateConflict,
)
from booking.domain.events import BookingCancelled, BookingWithdrawn, DomainEvent
from booking.domain.models import (
    Actor,
    Booking,
    BookingId,
    BookingRequest,
    BookingStatus,
    Cancellation,
    MusicianId,
    TimeRange,
)
from booking.domain.pricing import price
from booking.ports.booking_details import BookingDetails, RoomDetails
from booking.ports.event_bus import EventBus
from booking.ports.repository import BookingRepository
from booking.services.booking_service import BookingService

VENUE_TIME = ZoneInfo("Asia/Omsk")


@dataclass(frozen=True)
class Reservation:
    booking: Booking
    room: RoomDetails
    repeated: bool = False


@dataclass
class Reservations:
    creator: BookingService
    repository: BookingRepository
    details: BookingDetails
    events: EventBus

    async def get(
        self, musician: MusicianId, booking_id: BookingId, *, repeated: bool = False
    ) -> Reservation:
        booking = await self.repository.find_by_id(booking_id)
        if booking is None or booking.musician_id != musician:
            raise BookingNotFound
        return Reservation(
            booking, await self.details.room(booking.room_id, active=False), repeated
        )

    async def cancel(
        self, actor: Actor, booking_id: BookingId, reason: str | None, now: datetime
    ) -> Reservation:
        if actor.role not in ("musician", "owner"):
            raise AccessDenied
        original = await self.repository.lock(booking_id)
        if original is None:
            raise BookingNotFound
        owner = actor.role == "owner"
        if owner:
            if not await self.repository.owns_room(actor.id, original.room_id):
                raise BookingNotFound
            if not reason or not reason.strip():
                raise CancellationReasonRequired
        elif original.musician_id != str(actor.id):
            raise BookingNotFound
        if original.status not in (BookingStatus.CREATED, BookingStatus.PAID):
            raise StateConflict
        if not owner and original.period.starts_at - now < timedelta(hours=24):
            raise StateConflict
        booking = replace(
            original,
            status=BookingStatus.WITHDRAWN if owner else BookingStatus.CANCELLED,
            cancellation=Cancellation(reason, str(actor.id), now),
        )
        await self.repository.save_cancellation(booking)
        if owner:
            assert reason is not None
            await self.events.publish(
                BookingWithdrawn(
                    event_id=DomainEvent.new_id(),
                    occurred_at=now,
                    booking_id=booking.id,
                    room_id=booking.room_id,
                    musician_id=booking.musician_id,
                    starts_at=booking.period.starts_at,
                    ends_at=booking.period.ends_at,
                    reason=reason,
                    withdrawn_by=str(actor.id),
                )
            )
            structlog.get_logger().info(
                "booking_withdrawn_notification",
                musician_id=booking.musician_id,
                booking_id=booking.id,
                reason=reason,
            )
        else:
            await self.events.publish(
                BookingCancelled(
                    event_id=DomainEvent.new_id(),
                    occurred_at=now,
                    booking_id=booking.id,
                    room_id=booking.room_id,
                    musician_id=booking.musician_id,
                    starts_at=booking.period.starts_at,
                    ends_at=booking.period.ends_at,
                )
            )
        return Reservation(booking, await self.details.room(booking.room_id, active=False))

    async def create(self, request: BookingRequest, key: UUID | None) -> Reservation:
        musician, room = request.musician_id, request.room_id
        period = TimeRange(
            request.period.starts_at.astimezone(VENUE_TIME),
            request.period.ends_at.astimezone(VENUE_TIME),
        )
        if key is not None:
            canonical = "|".join((room, period.starts_at.isoformat(), period.ends_at.isoformat()))
            fingerprint = sha256(canonical.encode()).hexdigest()
            previous = await self.details.lock_key(musician, key)
            if previous:
                if previous[0] != fingerprint:
                    raise IdempotencyKeyReused
                return await self.get(musician, previous[1], repeated=True)
        if period.starts_at.date() != period.ends_at.date():
            raise InvalidPeriod
        info = await self.details.room(room, active=True)
        rates = await self.details.tariffs(room, period.starts_at.weekday())
        booking = await self.creator.create(
            BookingRequest(room, musician, period), payment=price(period, rates)
        )
        if key is not None:
            await self.details.remember(booking, key, fingerprint)
        return Reservation(booking, info)
