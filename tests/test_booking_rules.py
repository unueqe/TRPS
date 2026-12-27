"""Tests for domain rules as pure functions.

Each rule is tested in isolation without HTTP, database, or service layer.
This is the lowest level of testing — rules are pure functions of their arguments.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from booking.domain.errors import (
    BookingTooLong,
    CancellationReasonRequired,
    InvalidAmount,
    InvalidPeriod,
    OutsideWorkingHours,
)
from booking.domain.models import (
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
from booking.domain.rules import (
    DEFAULT_MAX_DURATION,
    DEFAULT_MIN_DURATION,
    WorkingHours,
    require_duration_at_most,
    require_not_in_past,
    require_valid_period,
    require_within_working_hours,
)

NOW = datetime(2030, 10, 14, 8, 0, tzinfo=UTC)


def _request(*, room: str = "standard-1", start_hour: int = 9, hours: int = 3) -> BookingRequest:
    starts_at = NOW.replace(hour=start_hour)
    return BookingRequest(
        room_id=RoomId(room),
        musician_id=MusicianId("m-1"),
        period=TimeRange(starts_at, starts_at + timedelta(hours=hours)),
    )


def test_time_range_rejects_reversed_interval() -> None:
    with pytest.raises(InvalidPeriod):
        TimeRange(NOW.replace(hour=12), NOW.replace(hour=9))


def test_time_range_rejects_zero_length_interval() -> None:
    with pytest.raises(InvalidPeriod):
        TimeRange(NOW.replace(hour=9), NOW.replace(hour=9))


def test_time_range_accepts_positive_interval() -> None:
    tr = TimeRange(NOW.replace(hour=9), NOW.replace(hour=12))
    assert tr.duration == timedelta(hours=3)


def test_duration_at_limit_is_accepted() -> None:
    request = _request(hours=4)
    require_duration_at_most(request, DEFAULT_MAX_DURATION)


def test_duration_above_limit_is_rejected() -> None:
    request = _request(hours=5)
    with pytest.raises(BookingTooLong):
        require_duration_at_most(request, DEFAULT_MAX_DURATION)


def test_shorter_than_minimum_slot_is_rejected() -> None:
    starts_at = NOW.replace(hour=9)
    ends_at = starts_at + timedelta(minutes=15)
    request = BookingRequest(
        room_id=RoomId("standard-1"),
        musician_id=MusicianId("m-1"),
        period=TimeRange(starts_at, ends_at),
    )
    with pytest.raises(InvalidPeriod):
        require_valid_period(request)


def test_duration_at_minimum_slot_is_accepted() -> None:
    starts_at = NOW.replace(hour=9)
    request = BookingRequest(
        room_id=RoomId("standard-1"),
        musician_id=MusicianId("m-1"),
        period=TimeRange(starts_at, starts_at + DEFAULT_MIN_DURATION),
    )
    require_valid_period(request)


def test_start_outside_working_hours_is_rejected() -> None:
    hours = WorkingHours()
    request = _request(start_hour=7, hours=2)
    with pytest.raises(OutsideWorkingHours):
        require_within_working_hours(request, hours)


def test_end_outside_working_hours_is_rejected() -> None:
    hours = WorkingHours()
    request = _request(start_hour=21, hours=2)
    with pytest.raises(OutsideWorkingHours):
        require_within_working_hours(request, hours)


def test_within_working_hours_is_accepted() -> None:
    hours = WorkingHours()
    request = _request(start_hour=10, hours=2)
    require_within_working_hours(request, hours)


def test_booking_in_the_past_is_rejected() -> None:
    request = _request(start_hour=7, hours=2)
    now = NOW.replace(hour=8)
    with pytest.raises(InvalidPeriod):
        require_not_in_past(request, now)


def test_booking_starting_now_is_accepted() -> None:
    request = _request(start_hour=8, hours=2)
    now = NOW.replace(hour=8)
    require_not_in_past(request, now)


def test_booking_in_the_future_is_accepted() -> None:
    request = _request(start_hour=10, hours=2)
    now = NOW.replace(hour=8)
    require_not_in_past(request, now)


def test_payment_amount_must_be_positive() -> None:
    with pytest.raises(InvalidAmount):
        PaymentInfo(amount=Decimal("0"))


def test_withdrawn_booking_requires_a_reason() -> None:
    with pytest.raises(CancellationReasonRequired):
        Booking(
            id=BookingId("b-1"),
            room_id=RoomId("standard-1"),
            musician_id=MusicianId("m-1"),
            period=TimeRange(NOW.replace(hour=9), NOW.replace(hour=12)),
            status=BookingStatus.WITHDRAWN,
            cancellation=Cancellation(reason="   "),
        )


def test_cancelled_booking_may_have_no_reason() -> None:
    booking = Booking(
        id=BookingId("b-1"),
        room_id=RoomId("standard-1"),
        musician_id=MusicianId("m-1"),
        period=TimeRange(NOW.replace(hour=9), NOW.replace(hour=12)),
        status=BookingStatus.CANCELLED,
    )

    assert booking.status is BookingStatus.CANCELLED
