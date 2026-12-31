"""State transitions § 4: allowed and forbidden transitions of a booking."""

import hmac
import json

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from booking.config import Settings
from booking.domain.models import Actor, BookingStatus
from tests.support import ALICE_ID, OWNER_ID, act_as, seed_booking

MUSICIAN = Actor(ALICE_ID, "musician")
OWNER = Actor(OWNER_ID, "owner")


def _cancel(client: TestClient, booking_id: str, *, owner: bool = False) -> int:
    act_as(client, OWNER if owner else MUSICIAN)
    body = {"reason": "repair"} if owner else {}
    return client.post(f"/v1/bookings/{booking_id}/cancellation", json=body).status_code


def test_created_to_paid_through_signed_webhook(client: TestClient, settings: Settings) -> None:
    booking_id = seed_booking(client, status=BookingStatus.CREATED)
    act_as(client, MUSICIAN)
    payment = client.post(f"/v1/bookings/{booking_id}/payment")
    assert payment.status_code == 200
    assert payment.json()["amount"] == "1000.00"
    settings.payment_webhook_secret = SecretStr("test")
    raw = json.dumps(payment.json()).encode()
    signature = hmac.digest(b"test", raw, "sha256").hex()
    response = client.post(
        "/v1/webhooks/payment", content=raw, headers={"X-Payment-Signature": signature}
    )
    assert response.status_code == 200
    assert response.json()["status"] == "paid"


def test_created_to_cancelled(client: TestClient) -> None:
    booking_id = seed_booking(client, status=BookingStatus.CREATED)
    assert _cancel(client, booking_id) == 200


def test_created_to_withdrawn(client: TestClient) -> None:
    booking_id = seed_booking(client, status=BookingStatus.CREATED)
    assert _cancel(client, booking_id, owner=True) == 200


def test_paid_to_cancelled(client: TestClient) -> None:
    booking_id = seed_booking(client, status=BookingStatus.PAID)
    assert _cancel(client, booking_id) == 200


def test_paid_to_withdrawn(client: TestClient) -> None:
    booking_id = seed_booking(client, status=BookingStatus.PAID)
    assert _cancel(client, booking_id, owner=True) == 200


@pytest.mark.parametrize(
    ("status", "action", "expected"),
    [
        (BookingStatus.CANCELLED, "cancel", 409),
        (BookingStatus.CANCELLED, "withdraw", 409),
        (BookingStatus.CANCELLED, "pay", 409),
        (BookingStatus.WITHDRAWN, "cancel", 409),
        (BookingStatus.WITHDRAWN, "withdraw", 409),
        (BookingStatus.WITHDRAWN, "pay", 409),
        (BookingStatus.COMPLETED, "cancel", 409),
        (BookingStatus.COMPLETED, "withdraw", 409),
        (BookingStatus.COMPLETED, "pay", 409),
        (BookingStatus.PAID, "pay", 409),
    ],
    ids=lambda value: value if isinstance(value, str) else getattr(value, "value", ""),
)
def test_forbidden_state_transitions(
    client: TestClient,
    status: BookingStatus,
    action: str,
    expected: int,
) -> None:
    booking_id = seed_booking(client, status=status)
    act_as(client, MUSICIAN)
    if action == "cancel":
        response = client.post(f"/v1/bookings/{booking_id}/cancellation")
    elif action == "withdraw":
        act_as(client, OWNER)
        response = client.post(f"/v1/bookings/{booking_id}/cancellation", json={"reason": "repair"})
    else:
        response = client.post(f"/v1/bookings/{booking_id}/payment")
    assert response.status_code == expected
    repository = client.app.state.repository  # type: ignore[attr-defined]
    stored = repository._bookings[[b.id for b in repository._bookings].index(booking_id)]
    assert stored.status == status
