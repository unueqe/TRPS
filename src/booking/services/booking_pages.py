"""Keyset pagination scoped to the authenticated actor and selection."""

from base64 import b64decode, urlsafe_b64encode
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from booking.domain.errors import AccessDenied, BookingNotFound, InvalidCursor, InvalidSelection
from booking.ports.repository import BookingRepository, Position
from booking.services.reservations import Reservation


@dataclass(frozen=True)
class Actor:
    id: UUID
    role: str


def _decode(cursor: str, scope: str) -> Position:
    try:
        raw = b64decode(cursor, altchars=b"-_", validate=True).decode("ascii")
        selection, timestamp, last = raw.split("|")
        start = datetime.fromisoformat(timestamp)
        if selection != scope or start.tzinfo != UTC:
            raise InvalidCursor
        return start, UUID(last)
    except ValueError as exc:
        raise InvalidCursor from exc


async def list_bookings(
    repository: BookingRepository,
    actor: Actor,
    *,
    mine: bool | None,
    venue: UUID | None,
    cursor: str | None,
    limit: int,
) -> tuple[list[Reservation], str | None]:
    if mine is False or (mine is None) == (venue is None):
        raise InvalidSelection
    if actor.role != ("musician" if mine else "owner"):
        raise AccessDenied
    if venue is not None and not await repository.owns_venue(actor.id, venue):
        raise BookingNotFound

    scope = f"{actor.id}:{venue or 'mine'}"
    after = _decode(cursor, scope) if cursor is not None else None
    rows = await repository.page(actor.id, venue, after, limit + 1)
    items = [Reservation(b, room) for b, room in rows[:limit]]
    if len(rows) <= limit:
        return items, None
    last = items[-1].booking
    stamp = last.period.starts_at.astimezone(UTC).isoformat()
    token = urlsafe_b64encode(f"{scope}|{stamp}|{last.id}".encode()).decode()
    return items, token
