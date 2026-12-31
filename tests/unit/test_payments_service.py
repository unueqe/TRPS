"""Payment service rules on an in-memory repository."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from booking.adapters.in_memory_repository import InMemoryBookingRepository
from booking.domain.errors import BookingNotFound, InvalidWebhook, StateConflict
from booking.domain.models import (
    Booking,
    BookingId,
    BookingStatus,
    MusicianId,
    PaymentInfo,
    RoomId,
    TimeRange,
)
from booking.services.payments import confirm, initiate

ALICE = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1")
BOB = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa2")
NOW = datetime(2030, 10, 14, 10, 0, tzinfo=UTC)
DEFAULT_PAYMENT = PaymentInfo(Decimal("1000.00"))


def _booking(
    *,
    musician: UUID = ALICE,
    status: BookingStatus = BookingStatus.CREATED,
    payment: PaymentInfo | None = DEFAULT_PAYMENT,
) -> Booking:
    return Booking(
        id=BookingId(str(uuid4())),
        room_id=RoomId("11111111-1111-1111-1111-111111111111"),
        musician_id=MusicianId(str(musician)),
        period=TimeRange(NOW, NOW + timedelta(hours=1)),
        status=status,
        payment=payment,
    )


@pytest.mark.asyncio
async def test_initiate_returns_same_transaction_on_retry() -> None:
    repo = InMemoryBookingRepository()
    booking = _booking()
    await repo.add(booking)
    first = await initiate(repo, booking.id, MusicianId(str(ALICE)))
    second = await initiate(repo, booking.id, MusicianId(str(ALICE)))
    assert first.transaction_id
    assert second == first
    stored = await repo.find_by_id(booking.id)
    assert stored is not None and stored.payment == first


@pytest.mark.asyncio
async def test_initiate_rejects_absent_foreign_and_final_bookings() -> None:
    repo = InMemoryBookingRepository()
    with pytest.raises(BookingNotFound):
        await initiate(repo, BookingId(str(uuid4())), MusicianId(str(ALICE)))
    booking = _booking()
    await repo.add(booking)
    with pytest.raises(BookingNotFound):
        await initiate(repo, booking.id, MusicianId(str(BOB)))
    paid = _booking(status=BookingStatus.PAID)
    await repo.add(paid)
    with pytest.raises(StateConflict):
        await initiate(repo, paid.id, MusicianId(str(ALICE)))
    no_payment = _booking(payment=None)
    await repo.add(no_payment)
    with pytest.raises(StateConflict):
        await initiate(repo, no_payment.id, MusicianId(str(ALICE)))


@pytest.mark.asyncio
async def test_confirm_marks_paid_and_rejects_bad_webhook() -> None:
    repo = InMemoryBookingRepository()
    booking = _booking(payment=PaymentInfo(Decimal("1000.00"), transaction_id="tx-1"))
    await repo.add(booking)
    with pytest.raises(InvalidWebhook):
        await confirm(repo, BookingId(str(uuid4())), "tx-1", Decimal("1000.00"), NOW)
    with pytest.raises(InvalidWebhook):
        await confirm(repo, booking.id, "wrong", Decimal("1000.00"), NOW)
    with pytest.raises(InvalidWebhook):
        await confirm(repo, booking.id, "tx-1", Decimal("999.00"), NOW)
    await confirm(repo, booking.id, "tx-1", Decimal("1000.00"), NOW)
    stored = await repo.find_by_id(booking.id)
    assert stored is not None
    assert stored.status is BookingStatus.PAID
    assert stored.payment is not None and stored.payment.paid_at == NOW
    with pytest.raises(StateConflict):
        await confirm(repo, booking.id, "tx-1", Decimal("1000.00"), NOW)


@pytest.mark.asyncio
async def test_confirm_rejects_created_booking_without_payment() -> None:
    repo = InMemoryBookingRepository()
    booking = _booking(payment=None)
    await repo.add(booking)
    with pytest.raises(InvalidWebhook):
        await confirm(repo, booking.id, "tx-1", Decimal("1000.00"), NOW)
