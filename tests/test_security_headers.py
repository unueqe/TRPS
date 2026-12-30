from pathlib import Path

import pytest
import yaml  # type: ignore[import-untyped]
from fastapi.testclient import TestClient

from booking.app import create_app
from booking.config import Environment, Settings


@pytest.mark.parametrize(
    ("path", "status"), [("/health", 200), ("/unknown", 404), ("/v1/bookings", 422)]
)
def test_headers(client: TestClient, path: str, status: int) -> None:
    response = client.get(path)
    assert response.status_code == status
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["Cache-Control"] == "no-store"


ORIGIN = "http://localhost:5173"


@pytest.mark.parametrize(
    ("origin", "method", "header", "status"),
    [
        (ORIGIN, "PUT", "Authorization, Content-Type, Idempotency-Key", 200),
        ("https://other.example", "GET", "Authorization", 400),
        (ORIGIN, "DELETE", "Authorization", 400),
        (ORIGIN, "POST", "X-Unknown", 400),
    ],
)
def test_preflight(client: TestClient, origin: str, method: str, header: str, status: int) -> None:
    response = client.options(
        "/v1/bookings",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": header,
        },
    )
    assert response.status_code == status
    assert response.headers["Cache-Control"] == "no-store"
    if status == 200:
        assert response.headers["Access-Control-Allow-Origin"] == ORIGIN
        assert response.headers["Access-Control-Allow-Credentials"] == "true"
        assert response.headers["Access-Control-Max-Age"] == "600"
    if origin != ORIGIN:
        assert "Access-Control-Allow-Origin" not in response.headers


def test_actual_origin(client: TestClient) -> None:
    headers = client.get("/health", headers={"Origin": ORIGIN}).headers
    assert headers["Access-Control-Allow-Origin"] == ORIGIN
    assert "Location" in headers["Access-Control-Expose-Headers"]
    assert (
        "Access-Control-Allow-Origin"
        not in client.get("/health", headers={"Origin": "https://other.example"}).headers
    )


@pytest.mark.parametrize(
    ("environment", "expected"), [("development", 200), ("test", 404), ("production", 404)]
)
def test_documentation(settings: Settings, environment: Environment, expected: int) -> None:
    app = create_app(settings.model_copy(update={"environment": environment}))
    # No lifespan needed for documentation or health probes.
    client = TestClient(app)
    try:
        for path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
            assert client.get(path).status_code == expected, path
        assert client.get("/health").status_code == 200
        assert client.get("/version").status_code == 200
        assert client.get("/v1/bookings?mine=true").status_code == 401
    finally:
        client.close()


def test_cors_methods_match_contract(client: TestClient) -> None:
    spec = Path(__file__).resolve().parents[1] / "docs/api/openapi.yaml"
    paths = yaml.safe_load(spec.read_text(encoding="utf-8"))["paths"]
    verbs = {
        method.upper()
        for item in paths.values()
        for method, op in item.items()
        if isinstance(op, dict) and "operationId" in op
    }
    for verb in verbs:
        response = client.options(
            "/v1/venues", headers={"Origin": ORIGIN, "Access-Control-Request-Method": verb}
        )
        assert response.status_code == 200
        assert set(response.headers["Access-Control-Allow-Methods"].split(", ")) == verbs


def test_production_cors(settings: Settings) -> None:
    config = Settings.model_validate(
        {
            **settings.model_dump(),
            "environment": "production",
            "cors_allowed_origins": ["https://studio.example"],
        }
    )
    client = TestClient(create_app(config))
    try:
        for origin in (ORIGIN, "https://studio.example"):
            response = client.get("/v1/bookings", headers={"Origin": origin})
            assert response.status_code == 401
            assert response.headers["Cache-Control"] == "no-store"
            expected = None if origin == ORIGIN else origin
            assert response.headers.get("Access-Control-Allow-Origin") == expected
    finally:
        client.close()
