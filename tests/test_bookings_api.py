"""Behaviour of the booking scenario, recorded before refactoring."""

import pytest
from fastapi.testclient import TestClient

PAYLOAD = {
    "room_id": "standard-1",
    "musician_id": "m-1",
    "starts_at": "2030-10-14T09:00:00Z",
    "ends_at": "2030-10-14T12:00:00Z",
}


def test_booking_is_created(client: TestClient) -> None:
    response = client.post("/bookings", json=PAYLOAD)
    assert response.status_code == 201
    body = response.json()
    assert body["room_id"] == "standard-1"
    assert body["id"]


def test_overlapping_booking_is_rejected(client: TestClient) -> None:
    client.post("/bookings", json=PAYLOAD)
    response = client.post("/bookings", json=PAYLOAD)
    assert response.status_code == 409


@pytest.mark.parametrize(
    ("starts_at", "ends_at", "reason"),
    [
        ("2030-10-14T12:00:00Z", "2030-10-14T09:00:00Z", "end-before-start"),
        ("2030-10-14T09:00:00Z", "2030-10-14T09:00:00Z", "zero-length"),
        ("2030-10-14T06:00:00Z", "2030-10-14T09:00:00Z", "before-opening"),
        ("2030-10-14T20:00:00Z", "2030-10-14T23:00:00Z", "after-closing"),
        ("2030-10-14T09:00:00Z", "2030-10-14T21:00:00Z", "too-long"),
    ],
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_invalid_interval_is_rejected(
    client: TestClient, starts_at: str, ends_at: str, reason: str
) -> None:
    payload = {**PAYLOAD, "starts_at": starts_at, "ends_at": ends_at}
    response = client.post("/bookings", json=payload)
    assert response.status_code == 422, reason
