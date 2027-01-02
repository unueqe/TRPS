"""Waiting for a condition instead of a fixed pause (ЛР 5)."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import aio_pika
from redis.asyncio import Redis

from booking.adapters.rabbitmq_consumer import RabbitMqConsumer
from booking.adapters.valkey_cache import ValkeyCache
from booking.config import Settings
from booking.domain.models import MusicianId
from booking.workers.cache_invalidator import (
    CACHE_INVALIDATION_BINDINGS,
    CacheInvalidationHandler,
)


async def wait_until(
    condition: Callable[[], Awaitable[bool]], timeout: float, interval: float = 0.05
) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not await condition():
        if loop.time() >= deadline:
            raise AssertionError(f"condition not met within {timeout} s")
        await asyncio.sleep(interval)


@asynccontextmanager
async def cache_invalidation_consumer(settings: Settings) -> AsyncIterator[None]:
    """Run the cache invalidation consumer inside the test: no worker in CI."""
    connection = await aio_pika.connect_robust(str(settings.broker_url))
    client = Redis.from_url(str(settings.cache_url))
    consumer = RabbitMqConsumer(
        channel=await connection.channel(),
        queue="booking.cache-invalidation",
        bindings=CACHE_INVALIDATION_BINDINGS,
        handler=CacheInvalidationHandler(ValkeyCache(client)),
        processed=None,
    )
    try:
        await consumer.setup()
        stop = asyncio.Event()
        task = asyncio.create_task(consumer.run_until(stop))
        try:
            yield
        finally:
            stop.set()
            await task
    finally:
        await connection.close()
        await client.aclose()


class SpyMail:
    """Mail spy for integration tests: records deliveries and can fail on demand."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []
        self.error: OSError | None = None

    async def send(self, to: str, subject: str, body: str) -> None:
        if self.error is not None:
            raise self.error
        self.sent.append((to, subject, body))

    def fail(self, error: OSError | None = None) -> None:
        self.error = error or OSError("mail server unavailable")

    def recover(self) -> None:
        self.error = None


class FixedContacts:
    """Musician e-mail lookup without touching the database."""

    def __init__(self, addresses: dict[str, str] | None = None) -> None:
        self.addresses = addresses or {
            "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1": "alice@example.com",
            "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa2": "bob@example.com",
        }

    async def email(self, musician_id: MusicianId) -> str | None:
        return self.addresses.get(str(musician_id))
