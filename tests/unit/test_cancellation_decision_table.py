"""Decision table § 3: who may terminate a booking and under which conditions."""

import pytest
from fastapi.testclient import TestClient

from booking.domain.models import Actor, BookingStatus
from tests.support import (
    ALICE_ID,
    BOB_ID,
    MODERATOR_ID,
    OWNER_ID,
    act_as,
    anonymous,
    seed_booking,
)

ACTIVE = BookingStatus.CREATED
MUSICIAN = Actor(ALICE_ID, "musician")
OTHER_MUSICIAN = Actor(BOB_ID, "musician")
OWNER = Actor(OWNER_ID, "owner")
FOREIGN_OWNER = Actor(BOB_ID, "owner")
MODERATOR = Actor(MODERATOR_ID, "moderator")


@pytest.mark.parametrize(
    (
        "role",
        "is_owner",
        "reason",
        "status",
        "hours_until_start",
        "expected_status",
        "expected_booking_status",
    ),
    [
        ("musician", True, None, BookingStatus.CREATED, 120, 200, "cancelled"),
        ("musician", False, None, BookingStatus.CREATED, 120, 404, "created"),
        ("musician", True, None, BookingStatus.CANCELLED, 120, 409, "cancelled"),
        ("musician", True, None, BookingStatus.COMPLETED, 120, 409, "completed"),
        ("musician", True, None, BookingStatus.WITHDRAWN, 120, 409, "withdrawn"),
        ("musician", True, None, BookingStatus.PAID, 120, 200, "cancelled"),
        ("musician", True, None, BookingStatus.CREATED, 23, 409, "created"),
        ("owner", True, "repair", BookingStatus.CREATED, 120, 200, "withdrawn"),
        ("owner", True, None, BookingStatus.CREATED, 120, 422, "created"),
        ("owner", True, "repair", BookingStatus.CANCELLED, 120, 409, "cancelled"),
        ("owner", True, "repair", BookingStatus.WITHDRAWN, 120, 409, "withdrawn"),
        ("owner", False, "repair", BookingStatus.CREATED, 120, 404, "created"),
        ("owner", True, "repair", BookingStatus.CREATED, 1, 200, "withdrawn"),
        ("moderator", True, "repair", BookingStatus.CREATED, 120, 403, "created"),
        ("anonymous", True, None, BookingStatus.CREATED, 120, 401, "created"),
    ],
    ids=[
        "musician-own-cancels",
        "musician-foreign-absent",
        "musician-double-cancel",
        "musician-cancel-completed",
        "musician-cancel-withdrawn",
        "musician-cancels-paid",
        "musician-late-cancel",
        "owner-withdraws",
        "owner-without-reason",
        "owner-withdraw-cancelled",
        "owner-double-withdraw",
        "owner-foreign-absent",
        "owner-ignores-24h-limit",
        "moderator-forbidden",
        "anonymous-unauthorized",
    ],
)
def test_cancellation_decision_table(
    client: TestClient,
    role: str,
    is_owner: bool,
    reason: str | None,
    status: BookingStatus,
    hours_until_start: int,
    expected_status: int,
    expected_booking_status: str,
) -> None:
    booking_id = seed_booking(
        client,
        musician=ALICE_ID,
        status=status,
        hours_until_start=hours_until_start,
    )
    if role == "anonymous":
        anonymous(client)
    elif role == "musician":
        act_as(client, MUSICIAN if is_owner else OTHER_MUSICIAN)
    elif role == "owner":
        act_as(client, OWNER if is_owner else FOREIGN_OWNER)
    else:
        act_as(client, MODERATOR)

    body = {"reason": reason} if reason is not None else {}
    response = client.post(f"/v1/bookings/{booking_id}/cancellation", json=body)

    assert response.status_code == expected_status
    if expected_status == 200:
        assert response.json()["status"] == expected_booking_status
    repository = client.app.state.repository  # type: ignore[attr-defined]
    stored = repository._bookings[[b.id for b in repository._bookings].index(booking_id)]
    assert stored.status == expected_booking_status
