"""Domain value objects and aggregate invariants."""

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from booking.domain.errors import CancellationReasonRequired, InvalidAmount, InvalidPeriod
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

START = datetime(2030, 10, 14, 9, 0, tzinfo=UTC)


def _range(start_hour: int, end_hour: int, *, minute: int = 0) -> TimeRange:
    start = START.replace(hour=start_hour, minute=minute)
    end = START.replace(hour=end_hour, minute=minute)
    return TimeRange(start, end)


def _booking(
    *,
    room: str = "room-1",
    status: BookingStatus = BookingStatus.CREATED,
    period: TimeRange | None = None,
    payment: PaymentInfo | None = None,
    cancellation: Cancellation | None = None,
) -> Booking:
    return Booking(
        id=BookingId("b-1"),
        room_id=RoomId(room),
        musician_id=MusicianId("m-1"),
        period=period or _range(9, 12),
        status=status,
        payment=payment,
        cancellation=cancellation,
    )


def test_time_range_overlap_table() -> None:
    base = _range(9, 12)
    cases = [
        (_range(9, 12), True, "same"),
        (_range(10, 11), True, "inside"),
        (_range(8, 10), True, "overlaps-start"),
        (_range(11, 13), True, "overlaps-end"),
        (_range(8, 13), True, "covers"),
        (_range(8, 9), False, "touches-before"),
        (_range(12, 13), False, "touches-after"),
        (_range(13, 14), False, "apart"),
    ]
    for other, expected, label in cases:
        assert base.overlaps(other) is expected, label
        assert other.overlaps(base) is expected, f"{label} (reverse)"


def test_touching_intervals_do_not_overlap_in_either_direction() -> None:
    first = _range(9, 12)
    second = _range(12, 14)
    assert not first.overlaps(second)
    assert not second.overlaps(first)


def test_overlap_boundary_around_touching() -> None:
    base = _range(9, 12)
    assert base.overlaps(_range(11, 13, minute=59))
    assert not base.overlaps(_range(12, 14))
    assert not base.overlaps(_range(12, 14, minute=1))


@pytest.mark.parametrize(
    ("status", "value"),
    [
        (BookingStatus.CREATED, "created"),
        (BookingStatus.PAID, "paid"),
        (BookingStatus.CANCELLED, "cancelled"),
        (BookingStatus.WITHDRAWN, "withdrawn"),
        (BookingStatus.COMPLETED, "completed"),
    ],
)
def test_booking_status_contract_values(status: BookingStatus, value: str) -> None:
    assert status == value
    assert status.value == value


def test_booking_conflicts_only_for_same_room_and_overlapping_period() -> None:
    same_room_overlap = _booking(room="room-1", period=_range(11, 13))
    other_room_overlap = _booking(room="room-2", period=_range(11, 13))
    same_room_touching = _booking(room="room-1", period=_range(12, 14))
    base = _booking(room="room-1", period=_range(9, 12))
    assert base.conflicts_with(same_room_overlap)
    assert not base.conflicts_with(other_room_overlap)
    assert not base.conflicts_with(same_room_touching)


def test_payment_defaults_and_positive_amount() -> None:
    payment = PaymentInfo(amount=Decimal("0.50"))
    assert payment.amount == Decimal("0.50")
    assert payment.transaction_id is None
    assert payment.paid_at is None
    assert PaymentInfo(amount=Decimal("1.00")).amount == Decimal("1.00")
    for amount in (Decimal("0"), Decimal("-0.01")):
        with pytest.raises(InvalidAmount) as error:
            PaymentInfo(amount=amount)
        assert str(error.value) == "payment amount must be positive"


def test_cancellation_defaults() -> None:
    cancellation = Cancellation()
    assert cancellation.reason is None
    assert cancellation.cancelled_by is None
    assert cancellation.cancelled_at is None


def test_booking_defaults() -> None:
    booking = _booking()
    assert booking.status is BookingStatus.CREATED
    assert booking.payment is None
    assert booking.cancellation is None


def test_withdrawn_booking_accepts_non_blank_reason() -> None:
    booking = _booking(
        status=BookingStatus.WITHDRAWN,
        cancellation=Cancellation(reason="repair"),
    )
    assert booking.cancellation is not None
    assert booking.cancellation.reason == "repair"


def test_withdrawn_booking_without_cancellation_is_rejected() -> None:
    with pytest.raises(CancellationReasonRequired) as error:
        _booking(status=BookingStatus.WITHDRAWN)
    assert str(error.value) == "withdrawn booking requires a reason"


def test_booking_omitted_optional_fields_are_none() -> None:
    booking = Booking(
        id=BookingId("b-1"),
        room_id=RoomId("room-1"),
        musician_id=MusicianId("m-1"),
        period=_range(9, 12),
    )
    assert booking.payment is None
    assert booking.cancellation is None


def test_newtype_names_are_stable() -> None:
    assert BookingId.__name__ == "BookingId"
    assert RoomId.__name__ == "RoomId"
    assert MusicianId.__name__ == "MusicianId"


def test_domain_value_objects_are_immutable_and_slotted() -> None:
    actor = Actor(uuid4(), "musician")
    period = _range(9, 12)
    payment = PaymentInfo(Decimal("100.00"))
    cancellation = Cancellation("repair")
    request = BookingRequest(RoomId("room-1"), MusicianId("m-1"), period)
    booking = _booking()

    with pytest.raises(FrozenInstanceError):
        actor.role = "owner"  # type: ignore[misc]
    for value in [period, payment, cancellation, request, booking]:
        assert not hasattr(value, "__dict__"), type(value).__name__
        field = next(iter(value.__dataclass_fields__))  # type: ignore[attr-defined]
        with pytest.raises(FrozenInstanceError):
            setattr(value, field, "changed")


def test_time_range_requires_ordered_bounds() -> None:
    for period in ((START, START), (START + timedelta(minutes=1), START)):
        with pytest.raises(InvalidPeriod) as error:
            TimeRange(*period)
        assert str(error.value) == "end must be after start"
