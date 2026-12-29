from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from booking.domain.models import TimeRange
from booking.domain.rules import DEFAULT_CLOSES_AT, DEFAULT_OPENS_AT
from booking.ports.catalog import Catalog
from booking.services.reservations import VENUE_TIME


@dataclass
class Slot:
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
        result.append(Slot(a, b, covered and not any(t.overlaps(segment) for t in busy)))
    return result
