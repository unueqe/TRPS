"""Compare all versioned operations with the contract."""

from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
import yaml  # type: ignore[import-untyped]
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema_rs import Draft202012Validator

from booking.api.dependencies import authenticate_request

pytestmark = pytest.mark.contract

SPEC = Path(__file__).resolve().parents[2] / "docs/api/openapi.yaml"


SPECIFICATION = yaml.safe_load(SPEC.read_text(encoding="utf-8"))
OPERATIONS = {
    (path, method): op
    for path, item in SPECIFICATION["paths"].items()
    for method, op in item.items()
    if method in {"get", "post", "put", "delete", "patch", "options", "head", "trace"}
}


def resolve(node: dict[str, Any]) -> dict[str, Any]:
    seen = set()
    while "$ref" in node:
        ref = node["$ref"]
        assert ref.startswith("#/") and ref not in seen, ref
        seen.add(ref)
        node = SPECIFICATION
        for key in ref[2:].split("/"):
            node = node[key]
    return node


def test_examples() -> None:
    for key, op in OPERATIONS.items():
        bodies = [op["requestBody"]] if "requestBody" in op else []
        successes = [
            resp for status, resp in op["responses"].items() if str(status).startswith("2")
        ]
        assert successes, key
        for body in bodies + successes:
            for name, media in resolve(body).get("content", {}).items():
                assert "example" in media or media.get("examples"), (key, name)
                for example in media.get("examples", {}).values():
                    assert "value" in resolve(example), key


def test_examples_match_schemas() -> None:
    for key, op in OPERATIONS.items():
        bodies = [op["requestBody"]] if "requestBody" in op else []
        for body in bodies + list(op["responses"].values()):
            for name, media in resolve(body).get("content", {}).items():
                examples = [media["example"]] if "example" in media else []
                examples.extend(
                    resolve(item)["value"] for item in media.get("examples", {}).values()
                )
                schema = {"components": SPECIFICATION["components"], **media["schema"]}
                validator = Draft202012Validator(schema, validate_formats=True)
                for example in examples:
                    assert validator.is_valid(example), (
                        key,
                        name,
                        list(validator.iter_errors(example)),
                    )


def test_business_routes(client: TestClient) -> None:
    app = client.app
    assert isinstance(app, FastAPI)
    actual = app.openapi()

    def business(path: str) -> bool:
        return path not in {"/health", "/version", "/docs", "/redoc", "/openapi.json"}

    expected = {key: op["operationId"] for key, op in OPERATIONS.items()}
    implemented = {
        (path, method): op["operationId"]
        for path, methods in actual["paths"].items()
        if business(path)
        for method, op in methods.items()
    }
    assert not implemented.keys() - expected.keys(), "Undocumented handler"
    assert not expected.keys() - implemented.keys(), "Missing handler"
    assert implemented == expected


def test_protected_errors(client: TestClient) -> None:
    app = client.app
    assert isinstance(app, FastAPI)
    spec = SPECIFICATION
    del app.dependency_overrides[authenticate_request]
    for path, method in OPERATIONS:
        operation = spec["paths"][path][method]
        if operation.get("security", spec["security"]) != [{"bearerAuth": []}]:
            continue
        assert "401" in operation["responses"]
        response = client.request(method.upper(), path.replace("{id}", str(uuid4())))
        assert response.status_code == 401, path
        assert response.json()["type"] == "urn:trps:problem:unauthorized"
