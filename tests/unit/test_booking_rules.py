"""Tests for domain rules as pure functions.

Each rule is tested in isolation without HTTP, database, or service layer.
This is the lowest level of testing — rules are pure functions of their arguments.
"""

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, time, timedelta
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
    DEFAULT_CLOSES_AT,
    DEFAULT_MAX_DURATION,
    DEFAULT_MIN_DURATION,
    DEFAULT_OPENS_AT,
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
    with pytest.raises(BookingTooLong) as error:
        require_duration_at_most(request, DEFAULT_MAX_DURATION)
    assert str(error.value) == f"duration exceeds {DEFAULT_MAX_DURATION}"


def test_shorter_than_minimum_slot_is_rejected() -> None:
    starts_at = NOW.replace(hour=9)
    ends_at = starts_at + timedelta(minutes=15)
    request = BookingRequest(
        room_id=RoomId("standard-1"),
        musician_id=MusicianId("m-1"),
        period=TimeRange(starts_at, ends_at),
    )
    with pytest.raises(InvalidPeriod) as error:
        require_valid_period(request)
    assert str(error.value) == "booking is shorter than the minimum slot"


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


def test_default_policy_constants_are_exact() -> None:
    assert time(8, 0) == DEFAULT_OPENS_AT
    assert time(22, 0) == DEFAULT_CLOSES_AT
    assert timedelta(hours=4) == DEFAULT_MAX_DURATION
    assert timedelta(minutes=30) == DEFAULT_MIN_DURATION


@pytest.mark.parametrize(
    ("hour", "minute", "expected"),
    [
        (7, 59, False),
        (8, 0, True),
        (8, 1, True),
        (21, 59, True),
        (22, 0, True),
        (22, 1, False),
    ],
)
def test_working_hours_boundaries(hour: int, minute: int, expected: bool) -> None:
    moment = NOW.replace(hour=hour, minute=minute)
    assert WorkingHours().contains(moment) is expected


@pytest.mark.parametrize(
    ("start_hour", "start_minute", "end_hour", "end_minute", "accepted"),
    [
        (7, 59, 9, 0, False),
        (8, 0, 22, 0, True),
        (8, 1, 22, 0, True),
        (20, 0, 22, 1, False),
    ],
)
def test_working_hours_rule_boundaries(
    start_hour: int,
    start_minute: int,
    end_hour: int,
    end_minute: int,
    accepted: bool,
) -> None:
    starts_at = NOW.replace(hour=start_hour, minute=start_minute)
    ends_at = NOW.replace(hour=end_hour, minute=end_minute)
    request = BookingRequest(
        room_id=RoomId("standard-1"),
        musician_id=MusicianId("m-1"),
        period=TimeRange(starts_at, ends_at),
    )
    if accepted:
        require_within_working_hours(request, WorkingHours())
    else:
        with pytest.raises(OutsideWorkingHours, match="outside working hours"):
            require_within_working_hours(request, WorkingHours())


@pytest.mark.parametrize(
    ("minutes", "accepted"),
    [(29, False), (30, True), (31, True)],
    ids=["below-minimum", "at-minimum", "above-minimum"],
)
def test_minimum_duration_boundaries(minutes: int, accepted: bool) -> None:
    starts_at = NOW.replace(hour=9)
    request = BookingRequest(
        room_id=RoomId("standard-1"),
        musician_id=MusicianId("m-1"),
        period=TimeRange(starts_at, starts_at + timedelta(minutes=minutes)),
    )
    if accepted:
        require_valid_period(request)
    else:
        with pytest.raises(InvalidPeriod, match="shorter than the minimum slot"):
            require_valid_period(request)


@pytest.mark.parametrize(
    ("duration", "accepted"),
    [
        (timedelta(hours=3, minutes=59), True),
        (timedelta(hours=4), True),
        (timedelta(hours=4, minutes=1), False),
    ],
    ids=["below-limit", "at-limit", "above-limit"],
)
def test_maximum_duration_boundaries(duration: timedelta, accepted: bool) -> None:
    starts_at = NOW.replace(hour=9)
    request = BookingRequest(
        room_id=RoomId("standard-1"),
        musician_id=MusicianId("m-1"),
        period=TimeRange(starts_at, starts_at + duration),
    )
    if accepted:
        require_duration_at_most(request, DEFAULT_MAX_DURATION)
    else:
        with pytest.raises(BookingTooLong):
            require_duration_at_most(request, DEFAULT_MAX_DURATION)


def test_past_boundary_is_strict() -> None:
    starts_at = NOW.replace(hour=9)
    request = BookingRequest(
        room_id=RoomId("standard-1"),
        musician_id=MusicianId("m-1"),
        period=TimeRange(starts_at, starts_at + timedelta(hours=1)),
    )
    require_not_in_past(request, starts_at)
    with pytest.raises(InvalidPeriod) as error:
        require_not_in_past(request, starts_at + timedelta(microseconds=1))
    assert str(error.value) == "booking starts in the past"


def test_working_hours_is_customisable_immutable_and_slotted() -> None:
    hours = WorkingHours(opens_at=time(9, 0), closes_at=time(18, 0))
    assert not hours.contains(NOW.replace(hour=8, minute=59))
    assert hours.contains(NOW.replace(hour=9, minute=0))
    assert hours.contains(NOW.replace(hour=18, minute=0))
    assert not hours.contains(NOW.replace(hour=18, minute=1))
    assert not hasattr(hours, "__dict__")
    with pytest.raises(FrozenInstanceError):
        hours.opens_at = time(10, 0)  # type: ignore[misc]


@pytest.mark.parametrize(
    ("start_hour", "end_hour", "message"),
    [
        (7, 9, "start is outside working hours"),
        (20, 23, "end is outside working hours"),
    ],
)
def test_working_hours_error_message_names_the_bad_boundary(
    start_hour: int, end_hour: int, message: str
) -> None:
    starts_at = NOW.replace(hour=start_hour)
    ends_at = NOW.replace(hour=end_hour)
    request = BookingRequest(
        room_id=RoomId("standard-1"),
        musician_id=MusicianId("m-1"),
        period=TimeRange(starts_at, ends_at),
    )
    with pytest.raises(OutsideWorkingHours) as error:
        require_within_working_hours(request, WorkingHours())
    assert str(error.value) == message
