"""End-to-end scenario through HTTP API, services and PostgreSQL."""

import hmac
import json
from uuid import UUID

import asyncpg
import pytest
from httpx import AsyncClient
from pydantic import SecretStr

from booking.config import Settings
from booking.domain.models import Actor
from tests.support import future_slot

pytestmark = pytest.mark.e2e

ALICE = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1"
ROOM = "11111111-1111-1111-1111-111111111111"


async def test_payment_round_trip(
    api: AsyncClient, actors: list[Actor], settings: Settings, seeded: asyncpg.Connection
) -> None:
    actors.append(Actor(UUID(ALICE), "musician"))
    response = await api.post(
        "bookings",
        json={"room_id": ROOM, **future_slot(days=5, hour=10, duration_hours=1)},
    )
    path = "bookings/" + response.json()["id"]
    url = path + "/payment"
    payment = (await api.post(url)).json()
    assert payment["amount"] == "1000.00"
    assert (await api.post(url)).json() == payment
    assert (await api.get(path)).json()["status"] == "created"

    async def submit(body: bytes) -> int:
        signature = hmac.digest(b"test", body, "sha256").hex()
        return (
            await api.post(
                "webhooks/payment", content=body, headers={"X-Payment-Signature": signature}
            )
        ).status_code

    raw = json.dumps(payment).encode()
    assert await submit(raw) == 400
    settings.payment_webhook_secret = SecretStr("test")
    assert (await api.post("webhooks/payment", content=raw)).status_code == 400
    assert await submit(b"bad") == 400
    for changes in [{"amount": "0.01"}, {"amount": "-1.00"}, {"transaction_id": "other"}]:
        assert await submit(json.dumps({**payment, **changes}).encode()) == 400
    assert await submit(raw) == 200
    assert (await api.get(path)).json()["status"] == "paid"
    assert await submit(raw) == 409
    assert (await api.post(url)).status_code == 409
    assert (
        await seeded.fetchval(
            "SELECT count(*) FROM booking_events WHERE event_type='BookingPaid' AND booking_id=$1",
            payment["booking_id"],
        )
        == 1
    )


async def test_registered_musician_flow(api: AsyncClient, seeded: asyncpg.Connection) -> None:
    credentials = {"email": "flow@example.com", "password": "demo-password"}
    registration = await api.post("auth/registration", json={**credentials, "display_name": "Flow"})
    assert registration.status_code == 201
    tokens = (await api.post("auth/token", json=credentials)).json()
    api.headers["Authorization"] = "Bearer " + tokens["access_token"]
    request = {"room_id": ROOM, **future_slot(days=5, hour=10, duration_hours=1)}
    result = await api.post("bookings", json=request)
    assert result.status_code == 201
    assert result.json()["musician_id"] == registration.json()["id"]
    body = {"refresh_token": tokens["refresh_token"]}
    owner = (
        await api.post(
            "auth/token", json={"email": "owner@example.com", "password": "Owner-Lab4-Demo!"}
        )
    ).json()
    api.headers["Authorization"] = "Bearer " + owner["access_token"]
    assert (await api.post("auth/logout", json=body)).status_code == 401
    assert (await api.post("bookings", json=request)).status_code == 403
    new = (await api.post("auth/refresh", json=body)).json()
    api.headers["Authorization"] = "Bearer " + new["access_token"]
    assert (await api.get("bookings?mine=true")).json()["items"] == [result.json()]
    await seeded.execute(
        "UPDATE refresh_tokens SET expires_at=now()-interval '1 hour',"
        " created_at=now()-interval '8 days'"
    )
    assert (
        await api.post("auth/refresh", json={"refresh_token": new["refresh_token"]})
    ).status_code == 401


async def test_owner_withdrawal_flow(api: AsyncClient, seeded: asyncpg.Connection) -> None:
    alice = (
        await api.post(
            "auth/token", json={"email": "alice@example.com", "password": "Alice-Lab4-Demo!"}
        )
    ).json()
    api.headers["Authorization"] = "Bearer " + alice["access_token"]
    slot = future_slot(days=5, hour=10, duration_hours=1)
    created = await api.post("bookings", json={"room_id": ROOM, **slot})
    assert created.status_code == 201
    path = "bookings/" + created.json()["id"]
    day = slot["starts_at"][:10]
    slots_url = f"rooms/{ROOM}/slots?date={day}"
    assert [s["available"] for s in (await api.get(slots_url)).json()] == [True, False, True]

    owner = (
        await api.post(
            "auth/token", json={"email": "owner@example.com", "password": "Owner-Lab4-Demo!"}
        )
    ).json()
    api.headers["Authorization"] = "Bearer " + owner["access_token"]
    withdrawn = await api.post(path + "/cancellation", json={"reason": "Ремонт"})
    assert withdrawn.status_code == 200
    assert withdrawn.json()["status"] == "withdrawn"
    assert [s["available"] for s in (await api.get(slots_url)).json()] == [True]
    row = await seeded.fetchrow(
        "SELECT payload->>'reason' AS reason, actor_id FROM booking_events"
        " WHERE booking_id=$1 AND event_type='BookingWithdrawn'",
        created.json()["id"],
    )
    assert row["reason"] == "Ремонт"
    assert str(row["actor_id"]) == "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1"
    assert (await api.post(path + "/cancellation", json={"reason": "Again"})).status_code == 409
    api.headers["Authorization"] = "Bearer " + alice["access_token"]
    assert (await api.get(path)).json()["status"] == "withdrawn"
