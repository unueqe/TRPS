"""Domain objects. No knowledge of HTTP, SQL or frameworks."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import NewType
from uuid import UUID

from booking.domain.errors import CancellationReasonRequired, InvalidAmount, InvalidPeriod

BookingId = NewType("BookingId", str)
RoomId = NewType("RoomId", str)
MusicianId = NewType("MusicianId", str)


@dataclass(frozen=True)
class Actor:
    id: UUID
    role: str


class BookingStatus(StrEnum):
    CREATED = "created"
    PAID = "paid"
    CANCELLED = "cancelled"  # by the musician (FR-08)
    WITHDRAWN = "withdrawn"  # by the owner, with a reason (FR-13)
    COMPLETED = "completed"


@dataclass(frozen=True, slots=True)
class TimeRange:
    """A half-open interval [starts_at, ends_at). Touching intervals do not overlap."""

    starts_at: datetime
    ends_at: datetime

    def __post_init__(self) -> None:
        """Invariant И-1: an empty or reversed interval cannot exist."""
        if self.ends_at <= self.starts_at:
            raise InvalidPeriod("end must be after start")

    @property
    def duration(self) -> timedelta:
        return self.ends_at - self.starts_at

    def overlaps(self, other: "TimeRange") -> bool:
        """Half-open semantics: touching intervals do not overlap."""
        return self.starts_at < other.ends_at and other.starts_at < self.ends_at


@dataclass(frozen=True, slots=True)
class PaymentInfo:
    """Payment of a booking: amount and gateway transaction details."""

    amount: Decimal
    transaction_id: str | None = None
    paid_at: datetime | None = None

    def __post_init__(self) -> None:
        """Invariant И-3: the payment amount is positive."""
        if self.amount <= 0:
            raise InvalidAmount("payment amount must be positive")


@dataclass(frozen=True, slots=True)
class Cancellation:
    """Reason, author and moment of a cancellation or withdrawal."""

    reason: str | None = None
    cancelled_by: str | None = None
    cancelled_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class BookingRequest:
    room_id: RoomId
    musician_id: MusicianId
    period: TimeRange


@dataclass(frozen=True, slots=True)
class Booking:
    id: BookingId
    room_id: RoomId
    musician_id: MusicianId
    period: TimeRange
    status: BookingStatus = BookingStatus.CREATED
    payment: PaymentInfo | None = None
    cancellation: Cancellation | None = None

    def __post_init__(self) -> None:
        """Invariant И-4: a withdrawal requires a non-empty reason."""
        if self.status is BookingStatus.WITHDRAWN:
            reason = self.cancellation.reason if self.cancellation is not None else None
            if reason is None or not reason.strip():
                raise CancellationReasonRequired("withdrawn booking requires a reason")

    def conflicts_with(self, other: "Booking") -> bool:
        return self.room_id == other.room_id and self.period.overlaps(other.period)
