from datetime import datetime
from uuid import UUID

import asyncpg

from booking.adapters.postgres_booking_details import PostgresBookingDetails
from booking.domain.errors import DuplicateResource, RoomNotFound, StateConflict
from booking.domain.models import RoomId, TimeRange
from booking.domain.pricing import Tariff
from booking.ports.catalog import Rate, Row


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

    async def owner(self, identifier: UUID, *, room: bool) -> UUID | None:
        sql = (
            """SELECT v.owner_id FROM rooms r JOIN venues v ON v.id=r.venue_id
                   WHERE r.id=$1 FOR UPDATE OF r"""
            if room
            else "SELECT owner_id FROM venues WHERE id=$1 FOR UPDATE"
        )
        result: UUID | None = await self.db.fetchval(sql, identifier)
        return result

    async def save_venue(self, actor: UUID, venue: UUID | None, name: str, address: str) -> Row:
        try:
            if venue is None:
                row = await self.db.fetchrow(
                    """
                    INSERT INTO venues(id,owner_id,name,address)
                    VALUES(gen_random_uuid(),$1,$2,$3) RETURNING id,name,address,status
                """,
                    actor,
                    name,
                    address,
                )
            else:
                row = await self.db.fetchrow(
                    """
                    UPDATE venues SET name=$2,address=$3,status='pending',
                      moderated_by=NULL,moderation_reason=NULL,updated_at=now()
                    WHERE id=$1 AND owner_id=$4 RETURNING id,name,address,status
                """,
                    venue,
                    name,
                    address,
                    actor,
                )
        except asyncpg.UniqueViolationError as exc:
            raise DuplicateResource from exc
        return dict(row)

    async def add_room(self, venue: UUID, name: str, equipment: str) -> Row:
        try:
            row = await self.db.fetchrow(
                """
                INSERT INTO rooms(id,venue_id,name,equipment)
                VALUES(gen_random_uuid(),$1,$2,$3) RETURNING id,venue_id,name,equipment,is_active
            """,
                venue,
                name,
                equipment,
            )
        except asyncpg.UniqueViolationError as exc:
            raise DuplicateResource from exc
        return dict(row)

    async def replace_rates(self, room: UUID, rates: list[Rate]) -> None:
        await self.db.execute("DELETE FROM tariffs WHERE room_id=$1", room)
        await self.db.executemany(
            """
            INSERT INTO tariffs(id,room_id,weekday,starts_at,ends_at,amount)
            VALUES(gen_random_uuid(),$1,$2,$3,$4,$5)
        """,
            [(room, day, t.start, t.end, t.rate) for day, t in rates],
        )

    async def moderate(self, venue: UUID, actor: UUID, decision: str, reason: str | None) -> Row:
        row = await self.db.fetchrow(
            """
            UPDATE venues SET status=$2,moderated_by=$3,moderation_reason=$4,updated_at=now()
             WHERE id=$1 AND status='pending'
             RETURNING id,name,address,status
        """,
            venue,
            decision,
            actor,
            reason,
        )
        if row is None:
            if await self.db.fetchval("SELECT 1 FROM venues WHERE id=$1", venue):
                raise StateConflict
            raise RoomNotFound
        return dict(row)
