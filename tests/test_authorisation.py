from fastapi import FastAPI
from fastapi.testclient import TestClient

from booking.api.dependencies import authenticate_request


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
