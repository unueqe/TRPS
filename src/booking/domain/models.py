"""Domain objects. No knowledge of HTTP, SQL or frameworks."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import NewType

from booking.domain.errors import InvalidPeriod

BookingId = NewType("BookingId", str)
RoomId = NewType("RoomId", str)
MusicianId = NewType("MusicianId", str)


@dataclass(frozen=True, slots=True)
class TimeRange:
    """A half-open interval [starts_at, ends_at). Touching intervals do not overlap."""

    starts_at: datetime
    ends_at: datetime

    def __post_init__(self) -> None:
        """Invariant: an empty or reversed interval cannot exist."""
        if self.ends_at <= self.starts_at:
            raise InvalidPeriod("end must be after start")

    @property
    def duration(self) -> timedelta:
        return self.ends_at - self.starts_at

    def overlaps(self, other: "TimeRange") -> bool:
        """Half-open semantics: touching intervals do not overlap."""
        return self.starts_at < other.ends_at and other.starts_at < self.ends_at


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

    def conflicts_with(self, other: "Booking") -> bool:
        return self.room_id == other.room_id and self.period.overlaps(other.period)
