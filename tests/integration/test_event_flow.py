"""Event publication after commit and delivery to an in-process consumer."""

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import asyncpg
import pytest
from httpx import AsyncClient

from booking.adapters.db import UnitOfWork
from booking.api.dependencies import get_booking_service
from booking.domain.models import BookingRequest, MusicianId, RoomId, TimeRange
from tests.doubles import SpyEventBus
from tests.integration.helpers import wait_until
from tests.support import future_slot

pytestmark = pytest.mark.integration

ROOM = "11111111-1111-1111-1111-111111111111"
ALICE = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1")
PROJECT_ROOT = Path(__file__).resolve().parents[2]


async def test_booking_created_event_reaches_notifications(
    api: AsyncClient,
    actors: list[object],
    spy_mail: object,
    running_notifications: None,
) -> None:
    from booking.domain.models import Actor

    actors.append(Actor(ALICE, "musician"))
    slot = future_slot(days=5, hour=10, duration_hours=1)
    response = await api.post("bookings", json={"room_id": ROOM, **slot})
    assert response.status_code == 201

    async def notified() -> bool:
        return bool(spy_mail.sent)  # type: ignore[attr-defined]

    await wait_until(notified, timeout=3.0)
    to, subject, _body = spy_mail.sent[0]  # type: ignore[attr-defined]
    assert to == "alice@example.com"
    assert subject == "Бронирование подтверждено"


async def test_event_is_published_only_after_commit(pool: asyncpg.Pool) -> None:
    for seed in sorted((PROJECT_ROOT / "seeds").glob("*.sql")):
        await pool.execute(seed.read_text(encoding="utf-8"))
    start = (datetime.now(UTC) + timedelta(days=40)).replace(
        hour=6, minute=0, second=0, microsecond=0
    )
    room = RoomId(ROOM)
    request = BookingRequest(
        room,
        MusicianId(str(ALICE)),
        TimeRange(start, start + timedelta(hours=1)),
    )
    try:
        events = SpyEventBus()
        async with asynccontextmanager(get_booking_service)(UnitOfWork(pool), events) as service:
            await service.create(request, None)
            assert events.events == []
        assert len(events.events) == 1

        rolled_back = SpyEventBus()
        with pytest.raises(RuntimeError, match="rollback"):
            async with asynccontextmanager(get_booking_service)(
                UnitOfWork(pool), rolled_back
            ) as service:
                await service.create(
                    BookingRequest(
                        room,
                        MusicianId(str(ALICE)),
                        TimeRange(start + timedelta(hours=2), start + timedelta(hours=3)),
                    ),
                    None,
                )
                raise RuntimeError("rollback")
        assert rolled_back.events == []
        count = await pool.fetchval(
            "SELECT count(*) FROM bookings WHERE room_id=$1 AND starts_at>=$2",
            room,
            start,
        )
        assert count == 1
    finally:
        await pool.execute("DELETE FROM bookings WHERE room_id=$1 AND starts_at>=$2", room, start)
