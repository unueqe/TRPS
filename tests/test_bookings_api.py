"""Behaviour of the booking scenario, recorded before refactoring."""

import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from booking.api.dependencies import authenticate_request
from booking.domain.models import Actor

PAYLOAD = {
    "room_id": "11111111-1111-1111-1111-111111111111",
    "starts_at": "2030-10-14T09:00:00+06:00",
    "ends_at": "2030-10-14T12:00:00+06:00",
}


def test_cancel_and_rebook(client: TestClient) -> None:
    path = "/v1/bookings"
    url = client.post(path, json=PAYLOAD).headers["Location"] + "/cancellation"
    assert client.post(url).json()["status"] == "cancelled"
    assert client.post(url).status_code == 409
    url = client.post(path, json=PAYLOAD).headers["Location"] + "/cancellation"
    app = client.app
    assert isinstance(app, FastAPI)
    app.dependency_overrides[authenticate_request] = lambda: Actor(
        UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1"), "owner"
    )
    assert client.post(url).status_code == 422
    assert client.post(url, json={"reason": "repair"}).json()["status"] == "withdrawn"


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
    app.dependency_overrides[authenticate_request] = lambda: Actor(
        UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa2"), "musician"
    )
    assert client.get(path).status_code == 404
    del app.dependency_overrides[authenticate_request]
    assert client.get(path).status_code == 401
    assert client.post("/v1/bookings", json=PAYLOAD).status_code == 401


@pytest.mark.parametrize(
    "field", json.loads(Path(__file__).with_name("forbidden_booking_fields.json").read_text())
)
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


VENUE = "dddddddd-dddd-dddd-dddd-ddddddddddd1"


@pytest.mark.parametrize(
    "query",
    [
        "",
        "mine=false",
        "mine=true&limit=0",
        "mine=true&limit=101",
        "mine=true&cursor=bad",
        "mine=true&cursor=@@@@",
        f"mine=true&venue_id={VENUE}",
    ],
)
def test_invalid_booking_selection(client: TestClient, query: str) -> None:
    response = client.get("/v1/bookings?" + query)
    assert response.status_code == 422
    assert response.json()["errors"]


def test_booking_pages(client: TestClient) -> None:
    path = "/v1/bookings"
    ids = []
    for _ in range(3):
        response = client.post(path, json={**PAYLOAD, "room_id": str(uuid4())})
        ids.append(response.json()["id"])
    first = client.get(path + "?mine=true&limit=2").json()
    cursor = first["next_cursor"]
    assert cursor
    second = client.get(path, params={"mine": "true", "limit": 2, "cursor": cursor}).json()
    assert [b["id"] for b in first["items"] + second["items"]] == sorted(ids)
    assert second["next_cursor"] is None
    app = client.app
    assert isinstance(app, FastAPI)
    app.dependency_overrides[authenticate_request] = lambda: Actor(uuid4(), "musician")
    assert client.get(path + "?mine=true").json() == {"items": [], "next_cursor": None}
    assert client.get(path, params={"mine": "true", "cursor": cursor}).status_code == 422


def test_owner_calendar(client: TestClient) -> None:
    app = client.app
    assert isinstance(app, FastAPI)
    path = "/v1/bookings"
    url = path + "?venue_id=" + VENUE
    booking = client.post(path, json=PAYLOAD).json()
    assert client.get(url).status_code == 403
    app.dependency_overrides[authenticate_request] = lambda: Actor(
        UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1"), "owner"
    )
    assert client.get(url).json() == {"items": [booking], "next_cursor": None}
    assert client.get(path + "?mine=true").status_code == 403
    assert client.get(path + "?venue_id=" + str(uuid4())).status_code == 404
    del app.dependency_overrides[authenticate_request]
    assert client.get(url).status_code == 401
