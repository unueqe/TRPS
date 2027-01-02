"""Repository against a real PostgreSQL. SQL cannot be verified on a stub."""

import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import asyncpg
import pytest

from booking.adapters.db import UnitOfWork
from booking.adapters.postgres_booking_repository import PostgresBookingRepository
from booking.api.dependencies import get_booking_service
from booking.domain.errors import (
    BookingNotFound,
    MusicianNotFound,
    RoomAlreadyBooked,
    RoomNotFound,
    StateConflict,
)
from booking.domain.models import (
    Actor,
    Booking,
    BookingId,
    BookingRequest,
    BookingStatus,
    Cancellation,
    MusicianId,
    PaymentInfo,
    RoomId,
    TimeRange,
)
from booking.services.reservations import Reservation, Reservations
from tests.doubles import SpyEventBus

pytestmark = pytest.mark.integration

ROOM_1 = RoomId("11111111-1111-1111-1111-111111111111")
ROOM_2 = RoomId("11111111-1111-1111-1111-111111111112")
MUSICIAN = MusicianId("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1")
OWNER = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1"
DAY = datetime(2026, 12, 1, tzinfo=UTC)


async def test_page_scope_and_equal_start_times(seeded: asyncpg.Connection) -> None:
    repository = PostgresBookingRepository(seeded)
    venue = UUID("dddddddd-dddd-dddd-dddd-ddddddddddd1")
    owner = UUID(OWNER)
    alice = UUID(MUSICIAN)
    first = _booking(1)
    second = replace(
        _booking(2, ROOM_2), musician_id=MusicianId("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa2")
    )
    await repository.add(second)
    await repository.add(first)
    assert await repository.owns_venue(owner, venue)
    assert not await repository.owns_venue(alice, venue)
    assert await repository.page(alice, venue, None, 1) == []
    mine = await repository.page(alice, None, None, 20)
    assert [b.id for b, _ in mine] == [first.id]
    page = await repository.page(owner, venue, None, 1)
    assert page[0][0].id == first.id
    assert page[0][1].contact == "+7 900 000-00-00"
    after = (first.period.starts_at, UUID(first.id))
    rest = await repository.page(owner, venue, after, 1)
    assert [b.id for b, _ in rest] == [second.id]


async def test_concurrent_retry_and_expiration(pool: asyncpg.Pool) -> None:
    for seed in sorted((Path(__file__).resolve().parents[2] / "seeds").glob("*.sql")):
        await pool.execute(seed.read_text(encoding="utf-8"))
    key = uuid4()
    start = (datetime.now(UTC) + timedelta(days=30)).replace(
        hour=6, minute=0, second=0, microsecond=0
    )

    async def create(at: datetime) -> Reservation:
        request = BookingRequest(ROOM_1, MUSICIAN, TimeRange(at, at + timedelta(hours=1)))
        events = SpyEventBus()
        async with asynccontextmanager(get_booking_service)(UnitOfWork(pool), events) as service:
            return await service.create(request, key)

    try:
        a, b = await asyncio.gather(create(start), create(start))
        assert a.repeated != b.repeated
        assert a.booking.id == b.booking.id
        assert a.booking.payment == PaymentInfo(Decimal("1000.00"))
        assert (
            await pool.fetchval(
                "SELECT count(*) FROM booking_events WHERE booking_id=$1", a.booking.id
            )
            == 1
        )
        assert (
            await pool.fetchval(
                "SELECT count(*) FROM bookings WHERE room_id=$1 AND starts_at=$2", ROOM_1, start
            )
            == 1
        )
        await pool.execute("UPDATE idempotency_keys SET expires_at=now() WHERE key=$1", key)
        later = await create(start + timedelta(hours=1))
        assert not later.repeated
        assert later.booking.id != a.booking.id
    finally:
        await pool.execute(
            "DELETE FROM bookings WHERE room_id=$1 AND starts_at IN ($2,$3)",
            ROOM_1,
            start,
            start + timedelta(hours=1),
        )


def _booking(
    number: int,
    room: RoomId = ROOM_1,
    start_hour: int = 9,
    hours: int = 3,
    status: BookingStatus = BookingStatus.CREATED,
    payment: PaymentInfo | None = None,
    cancellation: Cancellation | None = None,
) -> Booking:
    starts_at = DAY.replace(hour=start_hour)
    if status in (BookingStatus.CANCELLED, BookingStatus.WITHDRAWN) and cancellation is None:
        reason = "changed plans" if status is BookingStatus.CANCELLED else "room maintenance"
        actor = str(MUSICIAN) if status is BookingStatus.CANCELLED else OWNER
        cancellation = Cancellation(
            reason=reason,
            cancelled_by=actor,
            cancelled_at=starts_at,
        )
    return Booking(
        id=BookingId(f"00000000-0000-0000-0000-00000000000{number}"),
        room_id=room,
        musician_id=MUSICIAN,
        period=TimeRange(starts_at, starts_at + timedelta(hours=hours)),
        status=status,
        payment=payment,
        cancellation=cancellation,
    )


async def test_cancellation_boundary(seeded: asyncpg.Connection) -> None:
    from booking.adapters.postgres_booking_details import PostgresBookingDetails
    from booking.adapters.system_clock import SystemClock, UuidIdGenerator
    from booking.services.booking_service import BookingService
    from booking.services.policies import policy_for

    repo = PostgresBookingRepository(seeded)
    events = SpyEventBus()
    service = Reservations(
        BookingService(repo, SystemClock(), UuidIdGenerator(), events, policy_for),
        repo,
        PostgresBookingDetails(seeded),
        events,
    )
    booking = _booking(1)
    await repo.add(booking)
    now = booking.period.starts_at - timedelta(hours=24)
    actor = Actor(UUID(MUSICIAN), "musician")
    with pytest.raises(StateConflict):
        await service.cancel(actor, booking.id, None, now + timedelta(seconds=1))
    with pytest.raises(BookingNotFound):
        await service.cancel(Actor(uuid4(), "owner"), booking.id, "closed", now)
    await service.cancel(actor, booking.id, None, now)
    with pytest.raises(StateConflict):
        await service.cancel(actor, booking.id, None, now)
    await repo.add(_booking(2))
    await service.cancel(Actor(UUID(OWNER), "owner"), _booking(2).id, "closed", now)
    saved = await repo.find_by_id(_booking(2).id)
    assert saved and saved.cancellation and saved.cancellation.reason == "closed"


async def test_booking_is_stored_and_read_back(seeded: asyncpg.Connection) -> None:
    repository = PostgresBookingRepository(seeded)
    booking = _booking(1)

    await repository.add(booking)
    found = await repository.find_by_id(booking.id)

    assert found is not None
    assert found.room_id == ROOM_1
    assert found.musician_id == MUSICIAN
    assert found.period == booking.period
    assert found.status is BookingStatus.CREATED


async def test_overlapping_booking_is_rejected_by_the_database(
    seeded: asyncpg.Connection,
) -> None:
    """The exclusion constraint, not the in-code check, does this."""
    repository = PostgresBookingRepository(seeded)
    await repository.add(_booking(1, start_hour=9, hours=3))

    with pytest.raises(RoomAlreadyBooked):
        await repository.add(_booking(2, start_hour=10, hours=1))


async def test_touching_intervals_are_allowed(seeded: asyncpg.Connection) -> None:
    """Half-open semantics in the database matches AC-03.3 and TimeRange.overlaps."""
    repository = PostgresBookingRepository(seeded)
    first = _booking(1, start_hour=9, hours=3)
    second = _booking(2, start_hour=12, hours=2)

    await repository.add(first)
    await repository.add(second)

    own = await repository.find_by_musician(MUSICIAN)
    assert [booking.id for booking in own] == [second.id, first.id]


async def test_other_room_is_independent(seeded: asyncpg.Connection) -> None:
    repository = PostgresBookingRepository(seeded)
    await repository.add(_booking(1, room=ROOM_1))

    await repository.add(_booking(2, room=ROOM_2))

    assert len(await repository.find_overlapping(ROOM_1, _booking(1).period)) == 1


async def test_cancelled_booking_does_not_block_the_room_and_keeps_details(
    seeded: asyncpg.Connection,
) -> None:
    """The constraint is partial: cancelled bookings do not occupy the room."""
    repository = PostgresBookingRepository(seeded)
    cancelled = _booking(1, status=BookingStatus.CANCELLED)
    await repository.add(cancelled)

    await repository.add(_booking(2, start_hour=10, hours=2))

    found = await repository.find_by_id(cancelled.id)
    assert found is not None
    assert found.cancellation == Cancellation(
        reason="changed plans",
        cancelled_by=str(MUSICIAN),
        cancelled_at=DAY.replace(hour=9),
    )
    assert len(await repository.find_overlapping(ROOM_1, _booking(2).period)) == 1


async def test_withdrawn_booking_reads_reason_and_author_from_events(
    seeded: asyncpg.Connection,
) -> None:
    repository = PostgresBookingRepository(seeded)
    withdrawn = _booking(1, status=BookingStatus.WITHDRAWN)

    await repository.add(withdrawn)
    found = await repository.find_by_id(withdrawn.id)

    assert found is not None
    assert found.status is BookingStatus.WITHDRAWN
    assert found.cancellation is not None
    assert found.cancellation.reason == "room maintenance"
    assert found.cancellation.cancelled_by == OWNER


async def test_cancellation_details_are_loaded_for_every_booking(
    seeded: asyncpg.Connection,
) -> None:
    """One query over all rows, not one query per booking."""
    repository = PostgresBookingRepository(seeded)
    cancelled = _booking(1, start_hour=9, status=BookingStatus.CANCELLED)
    withdrawn = _booking(2, start_hour=12, status=BookingStatus.WITHDRAWN)

    await repository.add(cancelled)
    await repository.add(withdrawn)
    found = {booking.id: booking for booking in await repository.find_by_musician(MUSICIAN)}
    cancelled_found = found[cancelled.id].cancellation
    withdrawn_found = found[withdrawn.id].cancellation

    assert cancelled_found is not None
    assert cancelled_found.reason == "changed plans"
    assert withdrawn_found is not None
    assert withdrawn_found.reason == "room maintenance"


async def test_paid_booking_round_trips_payment(seeded: asyncpg.Connection) -> None:
    repository = PostgresBookingRepository(seeded)
    paid_at = DAY.replace(hour=10)
    payment = PaymentInfo(
        amount=Decimal("1500.00"),
        transaction_id="transaction-1",
        paid_at=paid_at,
    )
    booking = _booking(1, status=BookingStatus.PAID, payment=payment)

    await repository.add(booking)
    found = await repository.find_by_id(booking.id)

    assert found is not None
    assert found.payment == payment


async def test_error_from_the_database_does_not_leak(seeded: asyncpg.Connection) -> None:
    """asyncpg exceptions must not cross the boundary."""
    repository = PostgresBookingRepository(seeded)
    await repository.add(_booking(1))

    with pytest.raises(RoomAlreadyBooked) as error:
        await repository.add(_booking(2, start_hour=10, hours=1))

    assert "asyncpg" not in type(error.value).__module__


async def test_booking_on_a_missing_room_is_a_domain_error(
    seeded: asyncpg.Connection,
) -> None:
    repository = PostgresBookingRepository(seeded)
    booking = _booking(1, room=RoomId("99999999-9999-9999-9999-999999999999"))

    with pytest.raises(RoomNotFound) as error:
        await repository.add(booking)

    assert "asyncpg" not in type(error.value).__module__


async def test_booking_for_a_missing_musician_is_a_domain_error(
    seeded: asyncpg.Connection,
) -> None:
    repository = PostgresBookingRepository(seeded)
    booking = _booking(1)
    booking = Booking(
        id=booking.id,
        room_id=booking.room_id,
        musician_id=MusicianId("99999999-9999-9999-9999-999999999999"),
        period=booking.period,
    )

    with pytest.raises(MusicianNotFound):
        await repository.add(booking)


@pytest.mark.parametrize(
    ("start_hour", "hours", "conflicts"),
    [
        (9, 3, 1),  # same
        (10, 1, 1),  # inside
        (8, 2, 1),  # overlaps start
        (11, 3, 1),  # overlaps end
        (7, 10, 1),  # covers
        (6, 3, 0),  # touches before
        (12, 2, 0),  # touches after
        (13, 1, 0),  # apart
    ],
    ids=[
        "same",
        "inside",
        "overlaps-start",
        "overlaps-end",
        "covers",
        "touches-before",
        "touches-after",
        "apart",
    ],
)
async def test_overlap_boundaries(
    seeded: asyncpg.Connection, start_hour: int, hours: int, conflicts: int
) -> None:
    """Eight cases of interval relation. The table is the point of this test."""
    repository = PostgresBookingRepository(seeded)
    await repository.add(_booking(1, start_hour=9, hours=3))

    candidate = _booking(9, start_hour=start_hour, hours=hours)
    found = await repository.find_overlapping(ROOM_1, candidate.period)

    assert len(found) == conflicts
