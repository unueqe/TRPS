"""Cache, deduplication store, publisher and contacts adapters without services."""

import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any, cast

import aio_pika
import pytest
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError

from booking.adapters.postgres_musician_contacts import PostgresMusicianContacts
from booking.adapters.rabbitmq_publisher import RabbitMqEventBus, _to_message, _to_payload
from booking.adapters.valkey_cache import ValkeyCache
from booking.adapters.valkey_processed_events import ValkeyProcessedEvents
from booking.domain.events import BookingCreated
from booking.domain.models import BookingId, MusicianId, RoomId
from booking.ports.processed_events import Claim
from booking.workers.errors import TransientFailure

NOW = datetime(2030, 10, 14, 9, 0, tzinfo=UTC)


class FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, bytes] = {}
        self.fail = False
        self.expiry: dict[str, int] = {}

    async def get(self, key: str) -> bytes | None:
        if self.fail:
            raise RedisConnectionError("down")
        return self.data.get(key)

    async def set(
        self,
        key: str,
        value: Any,
        ex: int | None = None,
        nx: bool = False,
    ) -> bool:
        if self.fail:
            raise RedisConnectionError("down")
        if nx and key in self.data:
            return False
        self.data[key] = value if isinstance(value, bytes) else str(value).encode()
        if ex is not None:
            self.expiry[key] = ex
        return True

    async def delete(self, *keys: str) -> int:
        if self.fail:
            raise RedisConnectionError("down")
        removed = 0
        for key in keys:
            removed += key in self.data
            self.data.pop(key, None)
        return removed

    async def set_corrupt(self, key: str, raw: bytes) -> None:
        self.data[key] = raw


def _redis(fake: FakeRedis) -> Redis:
    return cast(Redis, fake)


async def test_cache_get_set_delete_and_failures() -> None:
    fake = FakeRedis()
    cache = ValkeyCache(_redis(fake))

    assert await cache.get("missing") is None
    await cache.set("key", {"a": 1}, ttl=5)
    assert await cache.get("key") == {"a": 1}
    await cache.delete("key", "other")
    assert await cache.get("key") is None

    fake.fail = True
    assert await cache.get("key") is None
    await cache.set("key", [1], ttl=5)
    await cache.delete("key")


async def test_cache_corrupt_json_is_a_miss() -> None:
    fake = FakeRedis()
    fake.data["bad"] = b"not-json"
    cache = ValkeyCache(_redis(fake))
    assert await cache.get("bad") is None


async def test_processed_events_lease_lifecycle() -> None:
    fake = FakeRedis()
    store = ValkeyProcessedEvents(_redis(fake))

    assert await store.claim("e-1", lease_seconds=60) is Claim.NEW
    assert fake.expiry["processed:e-1"] == 60
    assert await store.claim("e-1", lease_seconds=60) is Claim.IN_PROGRESS
    await store.mark_done("e-1", keep_seconds=24 * 3600)
    assert await store.claim("e-1", lease_seconds=60) is Claim.DONE
    await store.release("e-1")
    assert "processed:e-1" not in fake.data
    assert await store.claim("e-1", lease_seconds=60) is Claim.NEW


async def test_processed_events_store_failure_is_transient() -> None:
    fake = FakeRedis()
    fake.fail = True
    store = ValkeyProcessedEvents(_redis(fake))
    with pytest.raises(TransientFailure):
        await store.claim("e-1", lease_seconds=60)
    with pytest.raises(TransientFailure):
        await store.mark_done("e-1", keep_seconds=60)
    with pytest.raises(TransientFailure):
        await store.release("e-1")


def _event() -> BookingCreated:
    return BookingCreated(
        event_id="e-1",
        occurred_at=NOW,
        booking_id=BookingId("b-1"),
        room_id=RoomId("r-1"),
        musician_id=MusicianId("m-1"),
        starts_at=NOW,
        ends_at=NOW.replace(hour=10),
    )


def test_message_carries_durability_and_payload() -> None:
    event = _event()
    message = _to_message(event)
    assert message.message_id == "e-1"
    assert message.delivery_mode == aio_pika.DeliveryMode.PERSISTENT
    assert message.headers == {"event_type": "BookingCreated"}
    payload = json.loads(message.body)
    assert payload["starts_at"] == "2030-10-14T09:00:00+00:00"
    assert "routing_key" not in payload
    assert _to_payload(event)["room_id"] == "r-1"


class FakeExchange:
    def __init__(self) -> None:
        self.published: list[tuple[aio_pika.Message, str]] = []
        self.fail = False

    async def publish(self, message: aio_pika.Message, routing_key: str) -> None:
        if self.fail:
            raise ConnectionError("broker down")
        self.published.append((message, routing_key))


class FakeChannel:
    def __init__(self, exchange: FakeExchange) -> None:
        self.exchange = exchange

    async def declare_exchange(self, *_args: Any, **_kwargs: Any) -> FakeExchange:
        return self.exchange


class FakeConnection:
    def __init__(self, exchange: FakeExchange) -> None:
        self.exchange = exchange
        self.closed = False
        self.channels = 0

    async def channel(self) -> FakeChannel:
        self.channels += 1
        return FakeChannel(self.exchange)

    async def close(self) -> None:
        self.closed = True


async def test_publisher_connects_lazily_and_publishes(monkeypatch: pytest.MonkeyPatch) -> None:
    exchange = FakeExchange()
    connection = FakeConnection(exchange)
    calls = 0

    async def connect(url: str) -> FakeConnection:
        nonlocal calls
        calls += 1
        assert url == "amqp://localhost/"
        return connection

    monkeypatch.setattr(aio_pika, "connect_robust", connect)
    bus = RabbitMqEventBus("amqp://localhost/")
    await bus.close()  # no connection yet
    await bus.publish(_event())
    await bus.publish(_event())
    assert calls == 1 and connection.channels == 1
    assert len(exchange.published) == 2
    assert exchange.published[0][1] == "booking.created"
    await bus.close()
    assert connection.closed


async def test_publisher_swallows_broker_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    exchange = FakeExchange()
    connection = FakeConnection(exchange)
    exchange.fail = True

    async def connect(_url: str) -> FakeConnection:
        return connection

    monkeypatch.setattr(aio_pika, "connect_robust", connect)
    bus = RabbitMqEventBus("amqp://localhost/")
    await bus.publish(_event())  # logged, not raised

    async def refused(_url: str) -> FakeConnection:
        raise ConnectionError("refused")

    monkeypatch.setattr(aio_pika, "connect_robust", refused)
    await RabbitMqEventBus("amqp://localhost/").publish(_event())


class FakePool:
    def __init__(self, result: str | None = None, fail: bool = False) -> None:
        self.result = result
        self.fail = fail
        self.queries = 0

    @asynccontextmanager
    async def acquire(self) -> Any:
        pool = self

        class Connection:
            async def fetchval(self, query: str, value: object) -> str | None:
                pool.queries += 1
                if pool.fail:
                    raise OSError("db down")
                return pool.result

        yield Connection()


async def test_musician_contacts_reads_email_and_classifies_failure() -> None:
    contacts = PostgresMusicianContacts(cast(Any, FakePool("a@example.com")))
    assert (
        await contacts.email(MusicianId("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1")) == "a@example.com"
    )

    missing = PostgresMusicianContacts(cast(Any, FakePool(None)))
    assert await missing.email(MusicianId("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1")) is None

    failing = PostgresMusicianContacts(cast(Any, FakePool(fail=True)))
    with pytest.raises(TransientFailure, match="musician directory unavailable"):
        await failing.email(MusicianId("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1"))
