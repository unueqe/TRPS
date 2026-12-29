"""Behaviour of the booking scenario, recorded before refactoring."""

from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from booking.api.dependencies import current_musician

PAYLOAD = {
    "room_id": "11111111-1111-1111-1111-111111111111",
    "starts_at": "2030-10-14T09:00:00+06:00",
    "ends_at": "2030-10-14T12:00:00+06:00",
}


def test_booking_is_created(client: TestClient) -> None:
    response = client.post("/v1/bookings", json=PAYLOAD)
    assert response.status_code == 201
    body = response.json()
    assert body["room_id"] == "11111111-1111-1111-1111-111111111111"
    assert body["id"]
    assert response.headers["Location"] == f"/v1/bookings/{body['id']}"
    assert client.get(response.headers["Location"]).json() == body


def test_retry_and_rate_change(client: TestClient) -> None:
    headers = {"Idempotency-Key": str(uuid4())}
    payload = {
        **PAYLOAD,
        "starts_at": "2030-10-14T17:00:00+06:00",
        "ends_at": "2030-10-14T20:00:00+06:00",
    }
    first = client.post("/v1/bookings", json=payload, headers=headers)
    assert first.status_code == 201
    assert first.json()["amount"] == "2100.00"
    retry = client.post("/v1/bookings", json=payload, headers=headers)
    assert retry.status_code == 200
    assert retry.json() == first.json()
    changed = client.post("/v1/bookings", json=PAYLOAD, headers=headers)
    assert changed.status_code == 422
    assert changed.json()["errors"][0]["field"] == "Idempotency-Key"


def test_other_musician_and_missing_token(client: TestClient) -> None:
    path = client.post("/v1/bookings", json=PAYLOAD).headers["Location"]
    app = client.app
    assert isinstance(app, FastAPI)
    app.dependency_overrides[current_musician] = lambda: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa2"
    assert client.get(path).status_code == 404
    del app.dependency_overrides[current_musician]
    assert client.get(path).status_code == 401
    assert client.post("/v1/bookings", json=PAYLOAD).status_code == 401


@pytest.mark.parametrize("field", ["musician_id", "user_id", "role"])
def test_reject_identity_fields(client: TestClient, field: str) -> None:
    response = client.post("/v1/bookings", json={**PAYLOAD, field: "unexpected"})
    assert response.status_code == 422


def test_overlapping_booking_is_rejected(client: TestClient) -> None:
    client.post("/v1/bookings", json=PAYLOAD)
    response = client.post("/v1/bookings", json=PAYLOAD)
    assert response.status_code == 409


@pytest.mark.parametrize(
    ("starts_at", "ends_at", "reason"),
    [
        ("2030-10-14T12:00:00+06:00", "2030-10-14T09:00:00+06:00", "end-before-start"),
        ("2030-10-14T09:00:00+06:00", "2030-10-14T09:00:00+06:00", "zero-length"),
        ("2030-10-14T06:00:00+06:00", "2030-10-14T09:00:00+06:00", "before-opening"),
        ("2030-10-14T20:00:00+06:00", "2030-10-14T23:00:00+06:00", "after-closing"),
        ("2030-10-14T09:00:00+06:00", "2030-10-14T21:00:00+06:00", "too-long"),
    ],
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_invalid_interval_is_rejected(
    client: TestClient, starts_at: str, ends_at: str, reason: str
) -> None:
    payload = {**PAYLOAD, "starts_at": starts_at, "ends_at": ends_at}
    response = client.post("/v1/bookings", json=payload)
    assert response.status_code == 422, reason
