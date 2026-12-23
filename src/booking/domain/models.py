"""Domain objects. No knowledge of HTTP, SQL or frameworks."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import NewType

from booking.domain.errors import InvalidPeriod

BookingId = NewType("BookingId", str)
SeatId = NewType("SeatId", str)
MusicianId = NewType("MusicianId", str)  # per ubiquitous language


class SeatKind(StrEnum):
    DESK = "desk"
    MEETING_ROOM = "meeting_room"


# Until seats are stored (LR 4A) the kind is encoded in the seat id,
# as in the original code: "room-1" is a meeting room, anything else a desk.
_KIND_BY_ID_PREFIX: dict[str, SeatKind] = {"room": SeatKind.MEETING_ROOM}


def seat_kind_of(seat_id: SeatId) -> SeatKind:
    return next(
        (
            kind
            for prefix, kind in _KIND_BY_ID_PREFIX.items()
            if seat_id.startswith(prefix)
        ),
        SeatKind.DESK,
    )


@dataclass(frozen=True, slots=True)
class TimeRange:
    """A half-open interval [starts_at, ends_at)."""

    starts_at: datetime
    ends_at: datetime

    def __post_init__(self) -> None:
        """Invariant of the value: an empty or reversed interval cannot exist."""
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
    seat_id: SeatId
    musician_id: MusicianId
    period: TimeRange


@dataclass(frozen=True, slots=True)
class Booking:
    id: BookingId
    seat_id: SeatId
    musician_id: MusicianId
    period: TimeRange

    def conflicts_with(self, other: "Booking") -> bool:
        return self.seat_id == other.seat_id and self.period.overlaps(other.period)
