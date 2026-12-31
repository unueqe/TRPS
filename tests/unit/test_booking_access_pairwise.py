"""Pairwise coverage § 5: role x ownership x status x reason for cancellation."""

import pytest
from fastapi.testclient import TestClient

from booking.domain.models import Actor, BookingStatus
from tests.support import (
    ALICE_ID,
    BOB_ID,
    MODERATOR_ID,
    OWNER_ID,
    act_as,
    seed_booking,
)

MUSICIAN = Actor(ALICE_ID, "musician")
OTHER_MUSICIAN = Actor(BOB_ID, "musician")
OWNER = Actor(OWNER_ID, "owner")
OTHER_OWNER = Actor(BOB_ID, "owner")
MODERATOR = Actor(MODERATOR_ID, "moderator")
ACTIVE = {BookingStatus.CREATED, BookingStatus.PAID}


@pytest.mark.parametrize(
    ("role", "ownership", "status", "reason"),
    [
        ("musician", "own", BookingStatus.CREATED, "present"),
        ("musician", "other", BookingStatus.PAID, "absent"),
        ("owner", "own", BookingStatus.CANCELLED, "absent"),
        ("owner", "other", BookingStatus.WITHDRAWN, "present"),
        ("moderator", "own", BookingStatus.PAID, "present"),
        ("moderator", "other", BookingStatus.CREATED, "absent"),
        ("musician", "own", BookingStatus.WITHDRAWN, "absent"),
        ("musician", "own", BookingStatus.COMPLETED, "present"),
        ("musician", "other", BookingStatus.CANCELLED, "present"),
        ("owner", "other", BookingStatus.COMPLETED, "absent"),
        ("owner", "own", BookingStatus.CREATED, "present"),
        ("owner", "own", BookingStatus.PAID, "present"),
        ("moderator", "own", BookingStatus.CANCELLED, "present"),
        ("moderator", "own", BookingStatus.WITHDRAWN, "present"),
        ("moderator", "own", BookingStatus.COMPLETED, "present"),
    ],
    ids=[
        "musician-own-created-reason",
        "musician-other-paid-no-reason",
        "owner-own-cancelled-no-reason",
        "owner-other-withdrawn-reason",
        "moderator-own-paid-reason",
        "moderator-other-created-no-reason",
        "musician-own-withdrawn-no-reason",
        "musician-own-completed-reason",
        "musician-other-cancelled-reason",
        "owner-other-completed-no-reason",
        "owner-own-created-reason",
        "owner-own-paid-reason",
        "moderator-own-cancelled-reason",
        "moderator-own-withdrawn-reason",
        "moderator-own-completed-reason",
    ],
)
def test_cancellation_access_pairwise_table(
    client: TestClient,
    role: str,
    ownership: str,
    status: BookingStatus,
    reason: str,
) -> None:
    booking_id = seed_booking(client, musician=ALICE_ID, status=status)
    if role == "musician":
        act_as(client, MUSICIAN if ownership == "own" else OTHER_MUSICIAN)
    elif role == "owner":
        act_as(client, OWNER if ownership == "own" else OTHER_OWNER)
    else:
        act_as(client, MODERATOR)

    body = {"reason": "repair"} if reason == "present" else {}
    response = client.post(f"/v1/bookings/{booking_id}/cancellation", json=body)

    if role == "moderator":
        expected, expected_status = 403, status
    elif role == "musician":
        if ownership == "other":
            expected, expected_status = 404, status
        elif status in ACTIVE:
            expected, expected_status = 200, BookingStatus.CANCELLED
        else:
            expected, expected_status = 409, status
    else:
        if ownership == "other":
            expected, expected_status = 404, status
        elif reason == "absent":
            expected, expected_status = 422, status
        elif status in ACTIVE:
            expected, expected_status = 200, BookingStatus.WITHDRAWN
        else:
            expected, expected_status = 409, status

    assert response.status_code == expected
    repository = client.app.state.repository  # type: ignore[attr-defined]
    stored = repository._bookings[[b.id for b in repository._bookings].index(booking_id)]
    assert stored.status is expected_status
