import hmac
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

import asyncpg
import pytest
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from booking.adapters.postgres_accounts import PostgresAccounts
from booking.api.dependencies import authenticate_request, get_unit_of_work
from booking.app import create_app
from booking.config import Settings
from booking.domain.errors import InvalidCredentials
from booking.domain.models import Actor
from booking.services.auth_service import AuthService
from booking.services.passwords import hash_password, verify_password

VENUE = "dddddddd-dddd-dddd-dddd-ddddddddddd1"
ROOM = "11111111-1111-1111-1111-111111111111"
OWNER = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1"
ALICE = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1"
MOD = "cccccccc-cccc-cccc-cccc-ccccccccccc1"


@pytest.fixture
def actors(test_app: FastAPI) -> list[Actor]:
    identities: list[Actor] = []

    async def actor(request: Request) -> Actor | None:
        return identities[-1] if identities else None

    test_app.dependency_overrides[authenticate_request] = actor
    return identities


@pytest.fixture
def test_app(settings: Settings, seeded: asyncpg.Connection) -> FastAPI:
    class TestTransaction:
        @asynccontextmanager
        async def begin(self) -> AsyncIterator[asyncpg.Connection]:
            async with seeded.transaction():
                yield seeded

    app = create_app(settings)
    app.dependency_overrides[get_unit_of_work] = TestTransaction

    return app


@pytest.fixture
async def api(test_app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=test_app), base_url="http://test/v1/"
    ) as client:
        yield client


async def test_registration(api: AsyncClient, seeded: asyncpg.Connection) -> None:
    data = {"email": "New@example.com", "display_name": "New", "password": "music-lab-demo"}
    assert (await api.post("auth/registration", json={**data, "role": "owner"})).status_code == 422
    result = await api.post("auth/registration", json=data)
    assert result.status_code == 201
    assert result.json()["role"] == "musician" and "password" not in result.json()
    assert (await api.post("auth/registration", json=data)).status_code == 409
    service = AuthService(PostgresAccounts(seeded))
    assert (
        str((await service.authenticate(data["email"], data["password"])).id) == result.json()["id"]
    )
    for email in (data["email"], "missing@example.com"):
        with pytest.raises(InvalidCredentials):
            await service.authenticate(email, "wrong")


async def test_seed_passwords(seeded: asyncpg.Connection) -> None:
    rows = await seeded.fetch("SELECT display_name,password_hash FROM users")
    assert len(rows) == 4
    for row in rows:
        assert verify_password(row["password_hash"], row["display_name"] + "-Lab4-Demo!")
    with pytest.raises(asyncpg.CheckViolationError):
        async with seeded.transaction():
            await seeded.execute("UPDATE users SET password_hash='plain'")
    changed = hash_password("changed")
    await seeded.execute("UPDATE users SET password_hash=$1 WHERE id=$2", changed, ALICE)
    placeholder = "$argon2id$v=19$m=65536,t=3,p=4$c2VlZHNhbHR2YWx1ZQ$" + "A" * 43
    await seeded.execute("UPDATE users SET password_hash=$1 WHERE id=$2", placeholder, OWNER)
    await seeded.execute((Path(__file__).resolve().parents[1] / "seeds/01_users.sql").read_text())
    assert await seeded.fetchval("SELECT password_hash FROM users WHERE id=$1", ALICE) == changed
    restored = await seeded.fetchval("SELECT password_hash FROM users WHERE id=$1", OWNER)
    assert verify_password(restored, "Owner-Lab4-Demo!")


async def test_public_catalog(api: AsyncClient, seeded: asyncpg.Connection) -> None:
    assert (await api.get("venues?limit=101")).status_code == 400
    assert (await api.get("venues?query=absent")).json()["items"] == []
    assert (await api.get("venues")).json()["items"][0]["id"] == VENUE
    assert len((await api.get("rooms", params={"venue_id": VENUE})).json()) == 3
    url = f"rooms/{ROOM}/slots?date=2035-02-01"
    assert (await api.get(url)).json()[0]["available"]
    await seeded.execute("UPDATE venues SET status='pending'")
    assert (await api.get("venues")).json()["items"] == []
    assert (await api.get(url)).status_code == 404


async def test_slot_occupancy(api: AsyncClient, actors: list[Actor]) -> None:
    actors.append(Actor(UUID(ALICE), "musician"))
    response = await api.post(
        "bookings",
        json={
            "room_id": ROOM,
            "starts_at": "2035-02-01T10:00:00+06:00",
            "ends_at": "2035-02-01T11:00:00+06:00",
        },
    )
    assert response.status_code == 201
    url = f"rooms/{ROOM}/slots?date=2035-02-01"
    assert [s["available"] for s in (await api.get(url)).json()] == [True, False, True]
    await api.post("bookings/" + response.json()["id"] + "/cancellation")
    assert [s["available"] for s in (await api.get(url)).json()] == [True]


async def test_manage_catalog(api: AsyncClient, actors: list[Actor]) -> None:
    actors.append(Actor(UUID(ALICE), "musician"))
    point = {"name": "Studio", "address": "New street"}
    assert (await api.post("venues", json=point)).status_code == 403
    actors.append(Actor(UUID(OWNER), "owner"))
    response = await api.post("venues", json=point)
    assert response.status_code == 201
    url = "venues/" + response.json()["id"]
    assert response.headers["Location"] == "/v1/" + url
    assert (await api.post("venues", json=point)).status_code == 409
    assert (await api.put(url, json={**point, "name": "Renamed"})).json()["name"] == "Renamed"
    room = await api.post(url + "/rooms", json={"name": "Stage"})
    assert room.status_code == 201
    assert (await api.post(url + "/rooms", json={"name": "Stage"})).status_code == 409
    path = "rooms/" + room.json()["id"] + "/tariffs"
    rate = {"weekday": None, "starts_at": "09:00", "ends_at": "15:00", "amount": "200.00"}
    assert (await api.put(path, json=[rate])).json() == [rate]
    for invalid in [[], [rate, {**rate, "weekday": "mon"}], [{**rate, "ends_at": "08:00"}]]:
        assert (await api.put(path, json=invalid)).status_code == 422
    actors.append(Actor(UUID(ALICE), "owner"))
    assert (await api.put(path, json=[rate])).status_code == 403


@pytest.mark.parametrize("decision", ["approved", "rejected"])
async def test_moderation(
    api: AsyncClient, actors: list[Actor], decision: str, seeded: asyncpg.Connection
) -> None:
    actors.append(Actor(UUID(OWNER), "owner"))
    response = await api.post("venues", json={"name": "Publication", "address": "Street"})
    venue = response.json()["id"]
    path = f"venues/{venue}/moderation"
    assert (await api.post(path, json={"decision": "approved"})).status_code == 403
    actors.append(Actor(UUID(MOD), "moderator"))
    assert (await api.post(path, json={"decision": "rejected"})).status_code == 422
    body = {"decision": decision}
    if decision == "rejected":
        body["reason"] = "x" * 500
    assert (await api.post(path, json=body)).json()["status"] == decision
    assert (await api.post(path, json=body)).status_code == 409
    visible = (await api.get("venues?query=Publication")).json()["items"]
    assert bool(visible) == (decision == "approved")
    row = await seeded.fetchrow(
        "SELECT moderated_by,moderation_reason FROM venues WHERE id=$1", venue
    )
    assert str(row["moderated_by"]) == MOD
    assert row["moderation_reason"] == body.get("reason")


async def test_payment_round_trip(
    api: AsyncClient, actors: list[Actor], settings: Settings, seeded: asyncpg.Connection
) -> None:
    actors.append(Actor(UUID(ALICE), "musician"))
    response = await api.post(
        "bookings",
        json={
            "room_id": ROOM,
            "starts_at": "2035-02-01T10:00:00+06:00",
            "ends_at": "2035-02-01T11:00:00+06:00",
        },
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
    for changes in [{"amount": "0.01"}, {"transaction_id": "other"}]:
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


async def test_fixed_price_and_foreign_cancellation(api: AsyncClient, actors: list[Actor]) -> None:
    owner = Actor(UUID(OWNER), "owner")
    musician = Actor(UUID(ALICE), "musician")
    actors.append(owner)
    path = f"rooms/{ROOM}/tariffs"
    rate = {"weekday": None, "starts_at": "08:00", "ends_at": "18:00", "amount": "500.00"}
    later = {**rate, "starts_at": "18:00", "ends_at": "22:00", "amount": "800.00"}
    body = {
        "room_id": ROOM,
        "starts_at": "2035-02-01T17:00:00+06:00",
        "ends_at": "2035-02-01T20:00:00+06:00",
    }
    assert (await api.put(path, json=[rate])).status_code == 200
    actors.append(musician)
    assert (await api.post("bookings", json=body)).status_code == 422
    actors.append(owner)
    assert (await api.put(path, json=[rate, later])).status_code == 200
    actors.append(musician)
    booking = (await api.post("bookings", json=body)).json()
    assert booking["amount"] == "2100.00"
    url = "bookings/" + booking["id"]
    actors.append(owner)
    assert (await api.put(path, json=[rate])).status_code == 200
    for role in ["musician", "owner"]:
        actors.append(Actor(UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa2"), role))
        assert (await api.post(url + "/cancellation", json={"reason": "closed"})).status_code == 404
    actors.append(musician)
    assert (await api.get(url)).json() == booking


async def test_session(api: AsyncClient, seeded: asyncpg.Connection) -> None:
    from hashlib import sha256

    result = await api.post(
        "auth/token", json={"email": "alice@example.com", "password": "Alice-Lab4-Demo!"}
    )
    assert result.status_code == 200
    pair = result.json()
    raw = pair["refresh_token"]
    assert (
        await seeded.fetchval("SELECT token_hash FROM refresh_tokens")
        == sha256(raw.encode()).hexdigest()
    )
    api.headers["Authorization"] = "Bearer " + raw
    assert (await api.get("bookings?mine=true")).status_code == 401
    api.headers["Authorization"] = "Bearer " + pair["access_token"]
    assert (await api.get("bookings?mine=true")).status_code == 200
    body = {"refresh_token": raw}
    new = (await api.post("auth/refresh", json=body)).json()
    assert new["refresh_token"] != raw
    assert (await api.post("auth/refresh", json=body)).status_code == 401
    body = {"refresh_token": new["refresh_token"]}
    assert (await api.post("auth/logout", json=body)).status_code == 204
    assert (await api.post("auth/refresh", json=body)).status_code == 401


async def test_login_limit(api: AsyncClient) -> None:
    for i in range(5):
        email = "alice@example.com" if i % 2 else "absent@example.com"
        response = await api.post("auth/token", json={"email": email, "password": "wrong"})
        assert response.status_code == 401
        assert response.json()["type"] == "urn:trps:problem:credentials"
    limited = await api.post(
        "auth/token", json={"email": "alice@example.com", "password": "Alice-Lab4-Demo!"}
    )
    assert limited.status_code == 429
    assert 1 <= int(limited.headers["Retry-After"]) <= 60
    assert limited.json()["type"] == "urn:trps:problem:rate-limit"


async def test_registered_musician_flow(api: AsyncClient, seeded: asyncpg.Connection) -> None:
    credentials = {"email": "flow@example.com", "password": "demo-password"}
    registration = await api.post("auth/registration", json={**credentials, "display_name": "Flow"})
    assert registration.status_code == 201
    tokens = (await api.post("auth/token", json=credentials)).json()
    api.headers["Authorization"] = "Bearer " + tokens["access_token"]
    request = {
        "room_id": ROOM,
        "starts_at": "2035-02-01T10:00:00+06:00",
        "ends_at": "2035-02-01T11:00:00+06:00",
    }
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


async def test_real_role_boundaries(api: AsyncClient) -> None:
    async def login(name: str) -> dict[str, str]:
        result = await api.post(
            "auth/token",
            json={"email": name.lower() + "@example.com", "password": name + "-Lab4-Demo!"},
        )
        assert result.status_code == 200
        return {"Authorization": "Bearer " + result.json()["access_token"]}

    alice, bob, owner, moderator = (
        await login("Alice"),
        await login("Bob"),
        await login("Owner"),
        await login("Moderator"),
    )
    data = {
        "room_id": ROOM,
        "starts_at": "2035-02-01T10:00:00+06:00",
        "ends_at": "2035-02-01T11:00:00+06:00",
    }
    created = await api.post("bookings", headers=bob, json=data)
    assert created.status_code == 201
    url = "bookings/" + created.json()["id"]
    for method, suffix in (("GET", ""), ("POST", "/payment"), ("POST", "/cancellation")):
        denied = await api.request(method, url + suffix, headers=alice)
        missing = await api.request(method, "bookings/" + VENUE + suffix, headers=alice)
        assert denied.status_code == missing.status_code == 404
        assert denied.json()["type"] == missing.json()["type"]
    assert (await api.get(url, headers=bob)).json() == created.json()
    assert (await api.put(f"rooms/{ROOM}/tariffs", headers=alice, json=[])).status_code == 403
    assert (await api.post(url + "/cancellation", headers=moderator)).status_code == 403
    assert (await api.post(url + "/cancellation", headers=owner)).status_code == 422
    withdrawn = await api.post(url + "/cancellation", headers=owner, json={"reason": "renovation"})
    assert withdrawn.json()["status"] == "withdrawn"
    venue = {"name": "Test", "address": "New"}
    assert (
        await api.post("venues", headers=owner, json={**venue, "owner_id": ALICE})
    ).status_code == 422
    point = await api.post("venues", headers=owner, json=venue)
    route = "venues/" + point.json()["id"] + "/moderation"
    decision = {"decision": "approved"}
    assert (await api.post(route, headers=owner, json=decision)).status_code == 403
    assert (
        await api.post(route, headers=moderator, json={**decision, "moderated_by": OWNER})
    ).status_code == 422
    assert (await api.post(route, headers=moderator, json=decision)).status_code == 200


async def test_contract_regressions(api: AsyncClient, actors: list[Actor]) -> None:
    for bad_date in ("0", "2035-02-30"):
        result = await api.get(f"rooms/{ROOM}/slots", params={"date": bad_date})
        assert result.status_code == 422
    result = await api.get("venues", params={"page": str(2**63)})
    assert result.status_code == 200 and result.json()["items"] == []
    actors.append(Actor(UUID(OWNER), "owner"))
    for field in ("name", "address"):
        body = {"name": "Test", "address": "Street", field: "test\x00"}
        assert (await api.post("venues", json=body)).status_code == 422
    for raw in (b"\xff", bytes(5)):
        result = await api.post("venues", content=raw, headers={"Content-Type": "application/json"})
        assert result.status_code == 422 and result.json()["errors"][0]["field"] == "body"
