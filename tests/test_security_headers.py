import pytest
from fastapi.testclient import TestClient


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
