from uuid import UUID

import asyncpg

from booking.domain.errors import RoomNotFound
from booking.domain.models import Booking, BookingId, MusicianId, RoomId
from booking.domain.pricing import Tariff
from booking.ports.booking_details import RoomDetails


class PostgresBookingDetails:
    def __init__(self, connection: asyncpg.Connection) -> None:
        self.connection = connection

    async def room(self, room: RoomId, *, active: bool) -> RoomDetails:
        row = await self.connection.fetchrow(
            """
            SELECT r.name, u.contact_info FROM rooms r
              JOIN venues v ON v.id = r.venue_id
              JOIN users u ON u.id = v.owner_id
             WHERE r.id = $1 AND (NOT $2::boolean OR (r.is_active AND v.status = 'approved'))
        """,
            room,
            active,
        )
        if row is None:
            raise RoomNotFound
        return RoomDetails(row["name"], row["contact_info"])

    async def tariffs(self, room: RoomId, weekday: int) -> list[Tariff]:
        day = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[weekday]
        rows = await self.connection.fetch(
            """
            SELECT starts_at, ends_at, amount FROM tariffs
             WHERE room_id = $1 AND (weekday IS NULL OR weekday = $2)
        """,
            room,
            day,
        )
        return [Tariff(row["starts_at"], row["ends_at"], row["amount"]) for row in rows]

    async def lock_key(self, musician: MusicianId, key: UUID) -> tuple[str, BookingId] | None:
        # Acquire before reading, even when the key has never been inserted.
        await self.connection.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))", f"{musician}:{key}"
        )
        row = await self.connection.fetchrow(
            """
            SELECT fingerprint, booking_id FROM idempotency_keys
             WHERE musician_id = $1 AND key = $2 AND expires_at > clock_timestamp()
        """,
            musician,
            key,
        )
        return (row["fingerprint"], BookingId(str(row["booking_id"]))) if row else None

    async def remember(self, booking: Booking, key: UUID, fingerprint: str) -> None:
        await self.connection.execute(
            """
            INSERT INTO idempotency_keys (musician_id, key, fingerprint, booking_id)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (musician_id, key) DO UPDATE SET
                fingerprint = excluded.fingerprint, booking_id = excluded.booking_id,
                expires_at = excluded.expires_at
        """,
            booking.musician_id,
            key,
            fingerprint,
            booking.id,
        )
