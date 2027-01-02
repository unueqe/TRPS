from datetime import date, datetime
from uuid import UUID

import structlog
from pydantic import BaseModel

from booking.domain.errors import AccessDenied, InvalidTariffs, RoomNotFound
from booking.domain.models import Actor, TimeRange
from booking.domain.rules import DEFAULT_CLOSES_AT, DEFAULT_OPENS_AT
from booking.ports.catalog import Catalog, Rate, Row
from booking.services.reservations import VENUE_TIME


class Slot(BaseModel):
    starts_at: datetime
    ends_at: datetime
    available: bool


async def slots(catalog: Catalog, room: UUID, day: date) -> list[Slot]:
    start = datetime.combine(day, DEFAULT_OPENS_AT, VENUE_TIME)
    end = datetime.combine(day, DEFAULT_CLOSES_AT, VENUE_TIME)
    rates, busy = await catalog.schedule(room, start, end)
    priced = [
        TimeRange(
            datetime.combine(day, t.start, VENUE_TIME), datetime.combine(day, t.end, VENUE_TIME)
        )
        for t in rates
    ]
    cuts = {start, end}
    for interval in priced + busy:
        for moment in (interval.starts_at, interval.ends_at):
            if start < moment < end:
                cuts.add(moment.astimezone(VENUE_TIME))
    result = []
    from itertools import pairwise

    for a, b in pairwise(sorted(cuts)):
        segment = TimeRange(a, b)
        covered = sum(t.overlaps(segment) for t in priced) == 1
        result.append(
            Slot(
                starts_at=a,
                ends_at=b,
                available=covered and not any(t.overlaps(segment) for t in busy),
            )
        )
    return result


async def require_owner(
    store: Catalog, actor: Actor, identifier: UUID | None = None, *, room: bool = False
) -> None:
    if actor.role != "owner":
        raise AccessDenied
    if identifier is not None:
        owner = await store.owner(identifier, room=room)
        if owner is None:
            raise RoomNotFound
        if owner != actor.id:
            raise AccessDenied


def validate_rates(rates: list[Rate]) -> None:
    for day in ("mon", "tue", "wed", "thu", "fri", "sat", "sun"):
        previous = None
        for rate in sorted(t for d, t in rates if d is None or d == day):
            if rate.start >= rate.end or (previous is not None and rate.start < previous):
                raise InvalidTariffs
            previous = rate.end


async def moderate(
    store: Catalog, actor: Actor, venue: UUID, decision: str, reason: str | None
) -> Row:
    if actor.role != "moderator":
        raise AccessDenied
    result = await store.moderate(
        venue, actor.id, decision, reason if decision == "rejected" else None
    )
    structlog.get_logger().info(
        "VenueApproved" if decision == "approved" else "VenueRejected",
        venue_id=str(venue),
        moderator_id=str(actor.id),
    )
    return result
