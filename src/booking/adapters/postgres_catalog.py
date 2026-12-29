from datetime import datetime
from uuid import UUID

import asyncpg

from booking.adapters.postgres_booking_details import PostgresBookingDetails
from booking.domain.errors import RoomNotFound
from booking.domain.models import RoomId, TimeRange
from booking.domain.pricing import Tariff
from booking.ports.catalog import Row


class PostgresCatalog:
    def __init__(self, connection: asyncpg.Connection) -> None:
        self.db = connection

    async def venues(self, query: str, offset: int, limit: int) -> list[Row]:
        rows = await self.db.fetch(
            """
            SELECT id,name,address,status FROM venues WHERE status='approved'
            AND (strpos(lower(name),lower($1))>0 OR strpos(lower(address),lower($1))>0)
            ORDER BY name,id OFFSET $2 LIMIT $3
        """,
            query,
            offset,
            limit,
        )
        return [dict(row) for row in rows]

    async def rooms(self, venue: UUID) -> list[Row]:
        if not await self.db.fetchval(
            "SELECT 1 FROM venues WHERE id=$1 AND status='approved'", venue
        ):
            raise RoomNotFound
        rows = await self.db.fetch(
            """
            SELECT id,venue_id,name,equipment,is_active FROM rooms
            WHERE venue_id=$1 AND is_active ORDER BY name,id
        """,
            venue,
        )
        return [dict(row) for row in rows]

    async def schedule(
        self, room: UUID, start: datetime, end: datetime
    ) -> tuple[list[Tariff], list[TimeRange]]:
        details = PostgresBookingDetails(self.db)
        identifier = RoomId(str(room))
        await details.room(identifier, active=True)
        tariffs = await details.tariffs(identifier, start.weekday())
        rows = await self.db.fetch(
            """
            SELECT starts_at,ends_at FROM bookings WHERE room_id=$1
            AND status IN ('created','paid') AND starts_at<$3 AND ends_at>$2
        """,
            room,
            start,
            end,
        )
        return tariffs, [TimeRange(row["starts_at"], row["ends_at"]) for row in rows]
