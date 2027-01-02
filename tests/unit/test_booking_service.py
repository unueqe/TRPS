"""The scenario, tested without a server and without a database."""

from datetime import UTC, datetime, timedelta

import pytest

from booking.adapters.in_memory_repository import InMemoryBookingRepository
from booking.domain.errors import BookingTooLong, InvalidPeriod, RoomAlreadyBooked
from booking.domain.events import BookingCreated
from booking.domain.models import BookingRequest, MusicianId, RoomId, TimeRange
from booking.services.booking_service import BookingService
from booking.services.policies import policy_for
from tests.doubles import FixedClock, SequentialIds, SpyEventBus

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
def service() -> tuple[BookingService, SpyEventBus]:
    events = SpyEventBus()
    return (
        BookingService(
            repository=InMemoryBookingRepository(),
            clock=FixedClock(NOW),
            ids=SequentialIds(),
            events=events,
            policy_for=policy_for,
        ),
        events,
    )


async def test_booking_gets_a_generated_id(service: tuple[BookingService, SpyEventBus]) -> None:
    booking_service, _ = service
    booking = await booking_service.create(_request())
    assert booking.id == "b-1"


async def test_second_booking_on_the_same_room_is_rejected(
    service: tuple[BookingService, SpyEventBus],
) -> None:
    booking_service, _ = service
    await booking_service.create(_request(start_hour=9, hours=3))
    with pytest.raises(RoomAlreadyBooked):
        await booking_service.create(_request(start_hour=10, hours=1))


async def test_touching_intervals_do_not_conflict(
    service: tuple[BookingService, SpyEventBus],
) -> None:
    """Half-open semantics: 9:00-12:00 and 12:00-14:00 coexist."""
    booking_service, _ = service
    await booking_service.create(_request(start_hour=9, hours=3))
    booking = await booking_service.create(_request(start_hour=12, hours=2))
    assert booking.id == "b-2"


async def test_other_room_is_free_at_the_same_time(
    service: tuple[BookingService, SpyEventBus],
) -> None:
    booking_service, _ = service
    await booking_service.create(_request(room="standard-1"))
    booking = await booking_service.create(_request(room="standard-2"))
    assert booking.room_id == "standard-2"


async def test_booking_created_event_is_published(
    service: tuple[BookingService, SpyEventBus],
) -> None:
    """Spy in use: the outgoing action is the requirement itself."""
    booking_service, events = service
    booking = await booking_service.create(_request())
    assert len(events.events) == 1
    event = events.events[0]
    assert isinstance(event, BookingCreated)
    assert event.event_id
    assert event.occurred_at == NOW
    assert event.booking_id == booking.id
    assert event.room_id == booking.room_id
    assert event.musician_id == booking.musician_id
    assert event.starts_at == booking.period.starts_at
    assert event.ends_at == booking.period.ends_at


async def test_rejected_booking_does_not_publish(
    service: tuple[BookingService, SpyEventBus],
) -> None:
    booking_service, events = service
    await booking_service.create(_request(start_hour=9, hours=3))
    with pytest.raises(RoomAlreadyBooked):
        await booking_service.create(_request(start_hour=10, hours=1))
    assert len(events.events) == 1


async def test_each_booking_gets_a_distinct_event_id(
    service: tuple[BookingService, SpyEventBus],
) -> None:
    booking_service, events = service
    await booking_service.create(_request(start_hour=9, hours=2))
    await booking_service.create(_request(start_hour=12, hours=2))
    assert events.events[0].event_id != events.events[1].event_id


async def test_booking_starting_a_minute_ago_is_rejected() -> None:
    """Boundary case: impossible to test before the clock became a seam."""
    events = SpyEventBus()
    booking_service = BookingService(
        repository=InMemoryBookingRepository(),
        clock=FixedClock(NOW.replace(hour=9, minute=1)),
        ids=SequentialIds(),
        events=events,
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
    service: tuple[BookingService, SpyEventBus],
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
