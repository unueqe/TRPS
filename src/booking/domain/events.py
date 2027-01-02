"""Domain events. The list comes from the event storming session (ЛР 2Б)."""

from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar
from uuid import uuid4

from booking.domain.models import BookingId, MusicianId, RoomId


@dataclass(frozen=True, slots=True)
class DomainEvent:
    """Base class. The id is generated with the event, not by the broker.

    A publisher that did not receive a confirmation republishes the same
    event; a broker-assigned id would differ and deduplication would fail.
    """

    # The kind of event, set by each subclass. A ClassVar is not a dataclass
    # field: it is not an __init__ argument and does not go into the payload.
    routing_key: ClassVar[str]

    event_id: str
    occurred_at: datetime

    @staticmethod
    def new_id() -> str:
        return str(uuid4())


@dataclass(frozen=True, slots=True)
class BookingCreated(DomainEvent):
    routing_key: ClassVar[str] = "booking.created"

    booking_id: BookingId
    room_id: RoomId
    musician_id: MusicianId
    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True, slots=True)
class BookingCancelled(DomainEvent):
    """Cancelled by the musician (FR-08)."""

    routing_key: ClassVar[str] = "booking.cancelled"

    booking_id: BookingId
    room_id: RoomId
    musician_id: MusicianId
    # The period travels with the event: cache invalidation needs the dates,
    # and a consumer must not query the database to understand an event.
    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True, slots=True)
class BookingWithdrawn(DomainEvent):
    """Withdrawn by the owner (FR-13). The musician is told why."""

    routing_key: ClassVar[str] = "booking.withdrawn"

    booking_id: BookingId
    room_id: RoomId
    musician_id: MusicianId
    starts_at: datetime
    ends_at: datetime
    reason: str  # invariant И-4: a withdrawn booking has a reason
    withdrawn_by: str  # the owner
