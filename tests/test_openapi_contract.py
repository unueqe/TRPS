"""Check the business operations before authentication is implemented."""

from pathlib import Path
from uuid import uuid4

import yaml  # type: ignore[import-untyped]
from fastapi import FastAPI
from fastapi.testclient import TestClient

from booking.api.dependencies import current_actor

SPEC = Path(__file__).resolve().parents[1] / "docs/api/openapi.yaml"


def test_business_routes(client: TestClient) -> None:
    app = client.app
    assert isinstance(app, FastAPI)
    spec = yaml.safe_load(SPEC.read_text(encoding="utf-8"))
    actual = app.openapi()

    def business(path: str) -> bool:
        return path.startswith("/v1/") and not path.startswith("/v1/auth/")

    expected = {
        (path, method): op["operationId"]
        for path, methods in spec["paths"].items()
        if business(path)
        for method, op in methods.items()
    }
    implemented = {
        (path, method): op["operationId"]
        for path, methods in actual["paths"].items()
        if business(path)
        for method, op in methods.items()
    }
    assert implemented == expected
    del app.dependency_overrides[current_actor]
    for path, method in expected:
        operation = spec["paths"][path][method]
        if operation.get("security", spec["security"]) != [{"bearerAuth": []}]:
            continue
        assert "401" in operation["responses"]
        response = client.request(method.upper(), path.replace("{id}", str(uuid4())))
        assert response.status_code == 401, path
        assert response.json()["type"] == "urn:trps:problem:unauthorized"
