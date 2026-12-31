"""Helpers shared by tests. Dates are relative to the current day, not fixed."""

import asyncio
from datetime import datetime, time, timedelta
from decimal import Decimal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from fastapi.testclient import TestClient

from booking.api.dependencies import authenticate_request
from booking.domain.models import (
    Actor,
    Booking,
    BookingId,
    BookingStatus,
    Cancellation,
    MusicianId,
    PaymentInfo,
    RoomId,
    TimeRange,
)

VENUE_TIME = ZoneInfo("Asia/Omsk")
ALICE_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1")
BOB_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa2")
OWNER_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1")
MODERATOR_ID = UUID("cccccccc-cccc-cccc-cccc-ccccccccccc1")
VENUE_ID = UUID("dddddddd-dddd-dddd-dddd-ddddddddddd1")
ROOM_ID = RoomId("11111111-1111-1111-1111-111111111111")


def future_day(days: int = 5) -> str:
    return (datetime.now(VENUE_TIME) + timedelta(days=days)).date().isoformat()


def future_moment(days: int = 5, hour: int = 9, minute: int = 0) -> str:
    day = (datetime.now(VENUE_TIME) + timedelta(days=days)).date()
    return datetime.combine(day, time(hour, minute), VENUE_TIME).isoformat()


def future_slot(*, days: int = 5, hour: int = 9, duration_hours: int = 3) -> dict[str, str]:
    day = (datetime.now(VENUE_TIME) + timedelta(days=days)).date()
    start = datetime.combine(day, time(hour), VENUE_TIME)
    end = start + timedelta(hours=duration_hours)
    return {"starts_at": start.isoformat(), "ends_at": end.isoformat()}


def act_as(client: TestClient, actor: Actor) -> None:
    app = client.app
    assert isinstance(app, FastAPI)
    app.dependency_overrides[authenticate_request] = lambda: actor


def anonymous(client: TestClient) -> None:
    app = client.app
    assert isinstance(app, FastAPI)
    app.dependency_overrides.pop(authenticate_request, None)


def seed_booking(
    client: TestClient,
    *,
    musician: UUID = ALICE_ID,
    room: RoomId = ROOM_ID,
    status: BookingStatus = BookingStatus.CREATED,
    hours_until_start: int = 120,
    booking_id: str | None = None,
) -> BookingId:
    start = datetime.now(VENUE_TIME) + timedelta(hours=hours_until_start)
    end = start + timedelta(hours=1)
    identifier = booking_id or str(uuid4())
    cancellation = None
    if status in (BookingStatus.CANCELLED, BookingStatus.WITHDRAWN):
        cancellation = Cancellation("seed reason", str(musician), start)
    booking = Booking(
        id=BookingId(identifier),
        room_id=room,
        musician_id=MusicianId(str(musician)),
        period=TimeRange(start, end),
        status=status,
        payment=PaymentInfo(Decimal("1000.00"))
        if status in (BookingStatus.CREATED, BookingStatus.PAID)
        else None,
        cancellation=cancellation,
    )
    repository = client.app.state.repository  # type: ignore[attr-defined]
    asyncio.run(repository.add(booking))
    return booking.id
