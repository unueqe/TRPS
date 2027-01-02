"""Events wait for the transaction to commit, then reach the target bus."""

from datetime import UTC, datetime

import pytest

from booking.domain.events import BookingCreated, DomainEvent
from booking.domain.models import BookingId, MusicianId, RoomId
from booking.services.after_commit import AfterCommitEventBus
from tests.doubles import SpyEventBus

NOW = datetime(2030, 10, 14, 9, 0, tzinfo=UTC)


def _event(identifier: str = "e-1") -> BookingCreated:
    return BookingCreated(
        event_id=identifier,
        occurred_at=NOW,
        booking_id=BookingId("b-1"),
        room_id=RoomId("r-1"),
        musician_id=MusicianId("m-1"),
        starts_at=NOW,
        ends_at=NOW.replace(hour=10),
    )


async def test_publish_is_buffered_until_flush() -> None:
    target = SpyEventBus()
    events = AfterCommitEventBus(target)

    await events.publish(_event("e-1"))
    await events.publish(_event("e-2"))
    assert target.events == []

    await events.flush()
    assert [event.event_id for event in target.events] == ["e-1", "e-2"]
    await events.flush()
    assert len(target.events) == 2


async def test_failed_target_publish_is_kept_out_of_the_buffer() -> None:
    class Failing:
        async def publish(self, event: DomainEvent) -> None:
            raise RuntimeError(event.event_id)

    events = AfterCommitEventBus(Failing())
    await events.publish(_event("e-1"))
    with pytest.raises(RuntimeError, match="e-1"):
        await events.flush()
    assert events._pending == []
