from datetime import datetime
from typing import Protocol
from uuid import UUID

from booking.domain.models import TimeRange
from booking.domain.pricing import Tariff

type Row = dict[str, object]


class Catalog(Protocol):
    async def venues(self, query: str, offset: int, limit: int) -> list[Row]: ...
    async def rooms(self, venue: UUID) -> list[Row]: ...
    async def schedule(
        self, room: UUID, start: datetime, end: datetime
    ) -> tuple[list[Tariff], list[TimeRange]]: ...
