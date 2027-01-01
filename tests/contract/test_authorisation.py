from uuid import uuid4

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from booking.api.dependencies import authenticate_request
from booking.config import Settings

pytestmark = pytest.mark.contract


def test_new_route_requires_authentication(client: TestClient) -> None:
    app = client.app
    assert isinstance(app, FastAPI)
    del app.dependency_overrides[authenticate_request]

    @app.get("/v1/new")
    async def new_operation() -> str:
        return "private"

    assert client.get("/v1/new").status_code == 401
    assert client.get("/health").status_code == 200
    assert client.get("/version").status_code == 200
    assert client.post("/v1/venues").status_code == 401


def test_reject_payment_and_filter_overrides(client: TestClient) -> None:
    url = "/v1/bookings/11111111-1111-1111-1111-111111111111/payment"
    assert client.post(url, json={"amount": "0.01"}).status_code == 422
    assert client.get("/v1/bookings?mine=true&role=owner").status_code == 422


def test_request_objects_forbid_unknown_fields() -> None:
    from booking.api.auth import Credentials, Refresh, Registration
    from booking.api.bookings import CancellationInput, CreateBookingRequest
    from booking.api.catalog import ModerationInput, RateInput, RoomInput, VenueInput
    from booking.api.payments import Payment

    for model in (
        Registration,
        Credentials,
        Refresh,
        CreateBookingRequest,
        CancellationInput,
        VenueInput,
        RoomInput,
        RateInput,
        ModerationInput,
        Payment,
    ):
        assert model.model_config.get("extra") == "forbid", model.__name__


def test_expired_access_rejected(client: TestClient, settings: Settings) -> None:
    app = client.app
    assert isinstance(app, FastAPI)
    del app.dependency_overrides[authenticate_request]
    expired = jwt.encode(
        {"sub": str(uuid4()), "typ": "access", "role": "musician", "iat": 1, "exp": 901},
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    response = client.get("/v1/bookings?mine=true", headers={"Authorization": "Bearer " + expired})
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
