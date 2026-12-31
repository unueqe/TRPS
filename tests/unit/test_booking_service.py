"""The scenario, tested without a server and without a database."""

from datetime import UTC, datetime, timedelta

import pytest

from booking.adapters.in_memory_repository import InMemoryBookingRepository
from booking.domain.errors import BookingTooLong, InvalidPeriod, RoomAlreadyBooked
from booking.domain.models import BookingRequest, MusicianId, RoomId, TimeRange
from booking.services.booking_service import BookingService
from booking.services.policies import policy_for
from tests.doubles import FixedClock, SequentialIds, SpyNotifier

NOW = datetime(2030, 10, 14, 8, 0, tzinfo=UTC)


def _request(
    *, room: str = "standard-1", musician: str = "m-1", start_hour: int = 9, hours: int = 3
) -> BookingRequest:
    starts_at = NOW.replace(hour=start_hour)
    return BookingRequest(
        room_id=RoomId(room),
        musician_id=MusicianId(musician),
        period=TimeRange(starts_at, starts_at + timedelta(hours=hours)),
    )


@pytest.fixture
def service() -> tuple[BookingService, SpyNotifier]:
    notifier = SpyNotifier()
    return (
        BookingService(
            repository=InMemoryBookingRepository(),
            clock=FixedClock(NOW),
            ids=SequentialIds(),
            notifier=notifier,
            policy_for=policy_for,
        ),
        notifier,
    )


async def test_booking_gets_a_generated_id(service: tuple[BookingService, SpyNotifier]) -> None:
    booking_service, _ = service
    booking = await booking_service.create(_request())
    assert booking.id == "b-1"


async def test_second_booking_on_the_same_room_is_rejected(
    service: tuple[BookingService, SpyNotifier],
) -> None:
    booking_service, _ = service
    await booking_service.create(_request(start_hour=9, hours=3))
    with pytest.raises(RoomAlreadyBooked):
        await booking_service.create(_request(start_hour=10, hours=1))


async def test_touching_intervals_do_not_conflict(
    service: tuple[BookingService, SpyNotifier],
) -> None:
    """Half-open semantics: 9:00-12:00 and 12:00-14:00 coexist."""
    booking_service, _ = service
    await booking_service.create(_request(start_hour=9, hours=3))
    booking = await booking_service.create(_request(start_hour=12, hours=2))
    assert booking.id == "b-2"


async def test_other_room_is_free_at_the_same_time(
    service: tuple[BookingService, SpyNotifier],
) -> None:
    booking_service, _ = service
    await booking_service.create(_request(room="standard-1"))
    booking = await booking_service.create(_request(room="standard-2"))
    assert booking.room_id == "standard-2"


async def test_musician_is_notified(service: tuple[BookingService, SpyNotifier]) -> None:
    """Spy in use: the outgoing action is the requirement itself."""
    booking_service, notifier = service
    booking = await booking_service.create(_request())
    assert notifier.notified == [(booking.musician_id, booking.id)]


async def test_rejected_booking_does_not_notify(
    service: tuple[BookingService, SpyNotifier],
) -> None:
    booking_service, notifier = service
    await booking_service.create(_request(start_hour=9, hours=3))
    with pytest.raises(RoomAlreadyBooked):
        await booking_service.create(_request(start_hour=10, hours=1))
    assert len(notifier.notified) == 1


async def test_booking_starting_a_minute_ago_is_rejected() -> None:
    """Boundary case: impossible to test before the clock became a seam."""
    notifier = SpyNotifier()
    booking_service = BookingService(
        repository=InMemoryBookingRepository(),
        clock=FixedClock(NOW.replace(hour=9, minute=1)),
        ids=SequentialIds(),
        notifier=notifier,
        policy_for=policy_for,
    )
    with pytest.raises(InvalidPeriod):
        await booking_service.create(_request(start_hour=9, hours=2))


@pytest.mark.parametrize(
    ("hours", "expected"),
    [(4, None), (5, BookingTooLong)],
    ids=["at-limit", "above-limit"],
)
async def test_duration_limit_boundary(
    service: tuple[BookingService, SpyNotifier],
    hours: int,
    expected: type[Exception] | None,
) -> None:
    booking_service, _ = service
    request = _request(start_hour=9, hours=hours)
    if expected is None:
        booking = await booking_service.create(request)
        assert booking.id == "b-1"
    else:
        with pytest.raises(expected):
            await booking_service.create(request)


def test_policy_for_returns_default_policy() -> None:
    """Strategy mechanism is in place: policy is selected by room_id."""
    policy = policy_for("any-room-id")
    assert policy.max_duration == timedelta(hours=4)
    assert policy.working_hours.opens_at.hour == 8
    assert policy.working_hours.closes_at.hour == 22
