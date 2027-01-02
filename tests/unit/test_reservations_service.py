"""Reservation scenario rules on an in-memory repository."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from booking.adapters.in_memory_repository import InMemoryBookingRepository
from booking.domain.errors import AccessDenied, BookingNotFound, IdempotencyKeyReused, InvalidPeriod
from booking.domain.models import (
    Actor,
    Booking,
    BookingId,
    BookingRequest,
    MusicianId,
    PaymentInfo,
    RoomId,
    TimeRange,
)
from booking.domain.pricing import Tariff
from booking.ports.booking_details import RoomDetails
from booking.services.booking_service import BookingService
from booking.services.policies import policy_for
from booking.services.reservations import Reservations
from tests.doubles import FixedClock, SequentialIds, SpyEventBus

NOW = datetime(2030, 10, 14, 8, 0, tzinfo=UTC)
ALICE = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1")
OWNER = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1")
ROOM = RoomId("11111111-1111-1111-1111-111111111111")


class Details:
    def __init__(self) -> None:
        self.keys: dict[tuple[MusicianId, UUID], tuple[str, BookingId]] = {}

    async def room(self, room: RoomId, *, active: bool) -> RoomDetails:
        return RoomDetails("Studio", None)

    async def tariffs(self, room: RoomId, weekday: int) -> list[Tariff]:
        return [
            Tariff(
                datetime.min.time().replace(hour=8),
                datetime.min.time().replace(hour=22),
                Decimal("1000"),
            )
        ]

    async def lock_key(self, musician: MusicianId, key: UUID) -> tuple[str, BookingId] | None:
        return self.keys.get((musician, key))

    async def remember(self, booking: Booking, key: UUID, fingerprint: str) -> None:
        self.keys[booking.musician_id, key] = (fingerprint, booking.id)


def _service() -> tuple[Reservations, InMemoryBookingRepository, Details]:
    repo = InMemoryBookingRepository()
    details = Details()
    events = SpyEventBus()
    creator = BookingService(
        repository=repo,
        clock=FixedClock(NOW),
        ids=SequentialIds(),
        events=events,
        policy_for=policy_for,
    )
    return Reservations(creator, repo, details, events), repo, details


def _request(start: datetime | None = None, end: datetime | None = None) -> BookingRequest:
    start = start or datetime(2030, 10, 15, 9, 0, tzinfo=UTC)
    end = end or start + timedelta(hours=2)
    return BookingRequest(ROOM, MusicianId(str(ALICE)), TimeRange(start, end))


@pytest.mark.asyncio
async def test_cancel_rejects_non_cancelling_role_and_missing_booking() -> None:
    service, _, _ = _service()
    with pytest.raises(AccessDenied):
        await service.cancel(Actor(uuid4(), "moderator"), BookingId(str(uuid4())), None, NOW)
    with pytest.raises(BookingNotFound):
        await service.cancel(Actor(ALICE, "musician"), BookingId(str(uuid4())), None, NOW)


@pytest.mark.asyncio
async def test_create_rejects_booking_spanning_two_days() -> None:
    service, _, _ = _service()
    request = _request(
        datetime(2030, 10, 15, 15, 0, tzinfo=UTC),
        datetime(2030, 10, 15, 19, 0, tzinfo=UTC),
    )
    with pytest.raises(InvalidPeriod):
        await service.create(request, None)


@pytest.mark.asyncio
async def test_same_key_with_different_body_is_rejected_and_same_body_repeats() -> None:
    service, repo, _ = _service()
    key = uuid4()
    first = await service.create(_request(), key)
    assert first.repeated is False
    assert first.booking.payment == PaymentInfo(Decimal("2000.00"))
    repeated = await service.create(_request(), key)
    assert repeated.repeated is True
    assert repeated.booking.id == first.booking.id
    with pytest.raises(IdempotencyKeyReused):
        await service.create(_request(start=datetime(2030, 10, 15, 10, 0, tzinfo=UTC)), key)
    assert len(repo._bookings) == 1
