import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response

from booking.domain.errors import MusicianNotFound, RoomNotFound, StorageUnavailable
from tests.support import future_slot

PAYLOAD = {
    "room_id": "11111111-1111-1111-1111-111111111111",
    **future_slot(days=5, hour=9, duration_hours=3),
}


def assert_problem(response: Response, status: int, code: str) -> None:
    assert response.status_code == status
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["status"] == status
    assert body["title"]
    assert body["type"] == f"urn:trps:problem:{code}"
    assert body["request_id"] == response.headers["X-Request-Id"]


def test_conflict(client: TestClient) -> None:
    assert client.post("/v1/bookings", json=PAYLOAD).status_code == 201
    response = client.post("/v1/bookings", json=PAYLOAD, headers={"X-Request-Id": "demo-1"})
    assert_problem(response, 409, "room-already-booked")
    assert response.json()["request_id"] == "demo-1"


def test_validation_fields(client: TestClient) -> None:
    response = client.post("/v1/bookings", json={"starts_at": "private-input"})
    assert_problem(response, 422, "validation")
    assert "private-input" not in response.text
    assert {e["field"] for e in response.json()["errors"]} >= {"starts_at", "ends_at"}


def test_period_error(client: TestClient) -> None:
    response = client.post("/v1/bookings", json={**PAYLOAD, "ends_at": PAYLOAD["starts_at"]})
    assert_problem(response, 422, "validation")
    assert "ends_at" in {e["field"] for e in response.json()["errors"]}


def test_router_errors(client: TestClient) -> None:
    assert_problem(client.get("/unknown"), 404, "missing")
    response = client.post("/health")
    assert_problem(response, 405, "http-405")
    assert "GET" in response.headers["allow"]


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (RoomNotFound, 404, "missing"),
        (MusicianNotFound, 404, "missing"),
        (StorageUnavailable, 503, "unavailable"),
        (RuntimeError, 500, "internal"),
    ],
)
def test_safe_failure(client: TestClient, error: type[Exception], status: int, code: str) -> None:
    app = client.app
    assert isinstance(app, FastAPI)

    @app.get("/failure")
    async def fail() -> None:
        raise error("private-database-detail")

    with TestClient(app, raise_server_exceptions=False) as probe:
        response = probe.get(
            "/failure", headers={"X-Request-Id": "demo-2", "Origin": "http://localhost:5173"}
        )
    assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert_problem(response, status, code)
    if error is RuntimeError:
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["X-Frame-Options"] == "DENY"
    assert response.json()["request_id"] == "demo-2"
    assert "private-database-detail" not in response.text
