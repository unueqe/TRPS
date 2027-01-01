"""PostgreSQL implementation of BookingRepository. Raw SQL by design."""

import json
from collections.abc import Mapping
from uuid import UUID

import asyncpg

from booking.domain.errors import MusicianNotFound, RoomAlreadyBooked, RoomNotFound
from booking.domain.models import (
    Booking,
    BookingId,
    BookingStatus,
    Cancellation,
    MusicianId,
    PaymentInfo,
    RoomId,
    TimeRange,
)
from booking.ports.booking_details import RoomDetails
from booking.ports.repository import Position

_INSERT = """
    INSERT INTO bookings (
        id, room_id, musician_id, starts_at, ends_at, status,
        amount, transaction_id, paid_at, cancelled_at
    )
    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
"""

_INSERT_EVENT = """
    INSERT INTO booking_events (id, booking_id, event_type, level, actor_id, payload)
    VALUES (gen_random_uuid(), $1, $2, 'INFO', $3, $4::jsonb)
"""

_FIND_OVERLAPPING = """
    SELECT id, room_id, musician_id, starts_at, ends_at, status,
           amount, transaction_id, paid_at, cancelled_at
      FROM bookings
     WHERE room_id = $1
       AND status IN ('created', 'paid')
       AND tstzrange(starts_at, ends_at, '[)') && tstzrange($2, $3, '[)')
"""

_FIND_BY_ID = """
    SELECT id, room_id, musician_id, starts_at, ends_at, status,
           amount, transaction_id, paid_at, cancelled_at
      FROM bookings
     WHERE id = $1
"""

_FIND_BY_MUSICIAN = """
    SELECT id, room_id, musician_id, starts_at, ends_at, status,
           amount, transaction_id, paid_at, cancelled_at
      FROM bookings
     WHERE musician_id = $1
     ORDER BY starts_at DESC
     LIMIT $2
"""

_FIND_CANCELLATION_EVENTS = """
    SELECT DISTINCT ON (booking_id)
           booking_id,
           actor_id,
           payload->>'reason' AS reason,
           created_at
      FROM booking_events
     WHERE booking_id = ANY($1::uuid[])
       AND event_type IN ('BookingCancelled', 'BookingWithdrawn')
     ORDER BY booking_id, created_at DESC, id DESC
"""

_EVENT_TYPE_BY_STATUS: dict[BookingStatus, str] = {
    BookingStatus.CREATED: "BookingCreated",
    BookingStatus.PAID: "BookingPaid",
    BookingStatus.CANCELLED: "BookingCancelled",
    BookingStatus.WITHDRAWN: "BookingWithdrawn",
}


class PostgresBookingRepository:
    """Implements BookingRepository over a PostgreSQL connection.

    Three responsibilities and no more: run the query, map rows to domain
    objects, translate database errors into domain errors. No business rules.
    """

    def __init__(self, connection: asyncpg.Connection) -> None:
        self._connection = connection

    async def lock(self, booking_id: BookingId) -> Booking | None:
        await self._connection.execute("SELECT id FROM bookings WHERE id=$1 FOR UPDATE", booking_id)
        return await self.find_by_id(booking_id)

    async def owns_room(self, actor: UUID, room: RoomId) -> bool:
        return bool(
            await self._connection.fetchval(
                """
            SELECT 1 FROM rooms r JOIN venues v ON v.id=r.venue_id
             WHERE r.id=$1 AND v.owner_id=$2
        """,
                room,
                actor,
            )
        )

    async def save_payment(self, booking: Booking) -> None:
        payment = booking.payment
        assert payment is not None
        await self._connection.execute(
            """
            UPDATE bookings SET transaction_id=$2,paid_at=$3,status=$4 WHERE id=$1
        """,
            booking.id,
            payment.transaction_id,
            payment.paid_at,
            booking.status.value,
        )
        if booking.status == BookingStatus.PAID:
            await self._insert_event(booking, "BookingPaid")

    async def save_cancellation(self, booking: Booking) -> None:
        assert booking.cancellation is not None
        await self._connection.execute(
            """
            UPDATE bookings SET status=$2, cancelled_at=$3 WHERE id=$1
        """,
            booking.id,
            booking.status.value,
            booking.cancellation.cancelled_at,
        )
        await self._insert_event(booking, _EVENT_TYPE_BY_STATUS[booking.status])

    async def owns_venue(self, actor: UUID, venue: UUID) -> bool:
        return bool(
            await self._connection.fetchval(
                "SELECT 1 FROM venues WHERE id = $1 AND owner_id = $2", venue, actor
            )
        )

    async def page(
        self, actor: UUID, venue: UUID | None, after: Position | None, limit: int
    ) -> list[tuple[Booking, RoomDetails]]:
        start, last_id = after or (None, None)
        rows = await self._connection.fetch(
            """
            SELECT b.*, r.name AS room_name, u.contact_info
              FROM bookings b
              JOIN rooms r ON r.id = b.room_id
              JOIN venues v ON v.id = r.venue_id
              JOIN users u ON u.id = v.owner_id
             WHERE (($2::uuid IS NULL AND b.musician_id = $1)
                 OR (v.id = $2 AND v.owner_id = $1))
               AND ($3::timestamptz IS NULL OR (b.starts_at, b.id) > ($3, $4::uuid))
             ORDER BY b.starts_at, b.id
             LIMIT $5
        """,
            actor,
            venue,
            start,
            last_id,
            limit,
        )
        bookings = await self._with_cancellations(rows)
        return [
            (b, RoomDetails(row["room_name"], row["contact_info"]))
            for b, row in zip(bookings, rows, strict=True)
        ]

    async def add(self, booking: Booking) -> None:
        payment = booking.payment
        cancellation = booking.cancellation
        try:
            await self._connection.execute(
                _INSERT,
                booking.id,
                booking.room_id,
                booking.musician_id,
                booking.period.starts_at,
                booking.period.ends_at,
                booking.status.value,
                payment.amount if payment is not None else None,
                payment.transaction_id if payment is not None else None,
                payment.paid_at if payment is not None else None,
                cancellation.cancelled_at if cancellation is not None else None,
            )
        except asyncpg.exceptions.ExclusionViolationError as error:
            # The exclusion constraint caught a race that the in-code check
            # cannot: two concurrent requests both saw no conflict.
            raise RoomAlreadyBooked(f"room {booking.room_id} is taken") from error
        except asyncpg.exceptions.ForeignKeyViolationError as error:
            match error.constraint_name:
                case "bookings_room_fk":
                    raise RoomNotFound(f"room {booking.room_id} does not exist") from error
                case "bookings_musician_fk":
                    raise MusicianNotFound(
                        f"musician {booking.musician_id} does not exist"
                    ) from error
                case _:
                    raise

        event_type = _EVENT_TYPE_BY_STATUS.get(booking.status)
        if event_type is not None:
            await self._insert_event(booking, event_type)

    async def _insert_event(self, booking: Booking, event_type: str) -> None:
        actor: str | None = str(booking.musician_id)
        payload: dict[str, object] = {
            "room_id": str(booking.room_id),
            "starts_at": booking.period.starts_at.isoformat(),
            "ends_at": booking.period.ends_at.isoformat(),
        }
        if booking.status is BookingStatus.PAID and booking.payment is not None:
            payload["transaction_id"] = booking.payment.transaction_id
        if booking.status in (BookingStatus.CANCELLED, BookingStatus.WITHDRAWN):
            cancellation = booking.cancellation
            actor = cancellation.cancelled_by if cancellation is not None else None
            payload["reason"] = cancellation.reason if cancellation is not None else None
        await self._connection.execute(
            _INSERT_EVENT,
            booking.id,
            event_type,
            actor,
            json.dumps(payload, ensure_ascii=False),
        )

    async def find_overlapping(self, room_id: RoomId, period: TimeRange) -> list[Booking]:
        rows = await self._connection.fetch(
            _FIND_OVERLAPPING, room_id, period.starts_at, period.ends_at
        )
        return await self._with_cancellations(rows)

    async def find_by_id(self, booking_id: BookingId) -> Booking | None:
        row = await self._connection.fetchrow(_FIND_BY_ID, booking_id)
        if row is None:
            return None
        [booking] = await self._with_cancellations([row])
        return booking

    async def find_by_musician(self, musician_id: MusicianId, limit: int = 20) -> list[Booking]:
        rows = await self._connection.fetch(_FIND_BY_MUSICIAN, musician_id, limit)
        return await self._with_cancellations(rows)

    async def _with_cancellations(self, rows: list[asyncpg.Record]) -> list[Booking]:
        """Load cancellation details for all rows at once, without N+1 queries."""
        if not rows:
            return []
        cancellations: dict[object, Cancellation] = {}
        terminal = ("cancelled", "withdrawn")
        if any(row["status"] in terminal for row in rows):
            found = await self._connection.fetch(
                _FIND_CANCELLATION_EVENTS, [row["id"] for row in rows]
            )
            events = {event["booking_id"]: event for event in found}
            for row in rows:
                if row["status"] not in terminal:
                    continue
                event = events.get(row["id"])
                cancellations[row["id"]] = _to_cancellation(row, event)
        return [_to_booking(row, cancellations.get(row["id"])) for row in rows]


def _to_booking(row: asyncpg.Record, cancellation: Cancellation | None) -> Booking:
    """Translate a row into a domain object.

    The two models differ by design: TimeRange is one value object and two
    columns; the cancellation reason and author live in the event journal.
    """
    payment = None
    if row["amount"] is not None:
        payment = PaymentInfo(
            amount=row["amount"],
            transaction_id=row["transaction_id"],
            paid_at=row["paid_at"],
        )
    return Booking(
        id=BookingId(str(row["id"])),
        room_id=RoomId(str(row["room_id"])),
        musician_id=MusicianId(str(row["musician_id"])),
        period=TimeRange(row["starts_at"], row["ends_at"]),
        status=BookingStatus(row["status"]),
        payment=payment,
        cancellation=cancellation,
    )


def _to_cancellation(row: asyncpg.Record, event: Mapping[str, object] | None) -> Cancellation:
    reason = str(event["reason"]) if event is not None and event["reason"] is not None else None
    actor = event["actor_id"] if event is not None else None
    cancelled_at = row["cancelled_at"]
    if cancelled_at is None and event is not None:
        cancelled_at = event["created_at"]
    return Cancellation(
        reason=reason,
        cancelled_by=str(actor) if actor is not None else None,
        cancelled_at=cancelled_at,
    )
