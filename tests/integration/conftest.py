"""Fixtures for integration tests that need a real broker and cache.

CI starts broker and cache with compose and publishes their ports locally;
the worker is not started because tests run consumers in-process.
"""

import asyncio
from collections.abc import AsyncIterator

import aio_pika
import pytest
import pytest_asyncio
from redis.asyncio import Redis

from booking.adapters.rabbitmq_consumer import RabbitMqConsumer
from booking.adapters.valkey_cache import ValkeyCache
from booking.adapters.valkey_processed_events import ValkeyProcessedEvents
from booking.config import Settings
from booking.workers.notifier import NotificationHandler
from tests.integration.helpers import (
    FixedContacts,
    SpyMail,
    cache_invalidation_consumer,
)

QUEUES = {
    "booking.notifications": "booking.notifications.dlq",
    "booking.cache-invalidation": "booking.cache-invalidation.dlq",
}


async def _purge_broker(channel: aio_pika.abc.AbstractChannel) -> None:
    await channel.declare_exchange("booking.events", aio_pika.ExchangeType.TOPIC, durable=True)
    for name, dlq in QUEUES.items():
        await channel.declare_queue(dlq, durable=True)
        queue = await channel.declare_queue(
            name,
            durable=True,
            arguments={
                "x-dead-letter-exchange": "",
                "x-dead-letter-routing-key": dlq,
            },
        )
        await queue.purge()
        dlq_queue = await channel.declare_queue(dlq, durable=True)
        await dlq_queue.purge()


@pytest_asyncio.fixture
async def broker(settings: Settings) -> AsyncIterator[aio_pika.abc.AbstractRobustConnection]:
    connection = await aio_pika.connect_robust(str(settings.broker_url))
    try:
        await _purge_broker(await connection.channel())
        yield connection
    finally:
        await connection.close()


@pytest_asyncio.fixture
async def valkey(settings: Settings) -> AsyncIterator[Redis]:
    client = Redis.from_url(str(settings.cache_url))
    await client.flushdb()
    try:
        yield client
    finally:
        await client.flushdb()
        await client.aclose()


@pytest.fixture
def cache(valkey: Redis) -> ValkeyCache:
    return ValkeyCache(valkey)


@pytest.fixture
def spy_mail() -> SpyMail:
    return SpyMail()


@pytest.fixture
def processed_events(valkey: Redis) -> ValkeyProcessedEvents:
    return ValkeyProcessedEvents(valkey)


@pytest_asyncio.fixture
async def notification_consumer(
    settings: Settings,
    broker: aio_pika.abc.AbstractRobustConnection,
    processed_events: ValkeyProcessedEvents,
    spy_mail: SpyMail,
) -> AsyncIterator[RabbitMqConsumer]:
    connection = await aio_pika.connect_robust(str(settings.broker_url))
    consumer = RabbitMqConsumer(
        channel=await connection.channel(),
        queue="booking.notifications",
        bindings=["booking.*"],
        handler=NotificationHandler(FixedContacts(), spy_mail),
        processed=processed_events,
        max_attempts=settings.notification_max_attempts,
        prefetch=10,
        lease_seconds=settings.processing_lease_seconds,
        keep_seconds=settings.processed_events_ttl_hours * 3600,
    )
    try:
        await consumer.setup()
        yield consumer
    finally:
        await connection.close()


@pytest_asyncio.fixture
async def running_notifications(
    notification_consumer: RabbitMqConsumer,
) -> AsyncIterator[None]:
    stop = asyncio.Event()
    task = asyncio.create_task(notification_consumer.run_until(stop))
    try:
        yield
    finally:
        stop.set()
        await task


@pytest_asyncio.fixture
async def cache_invalidation(
    settings: Settings,
    broker: aio_pika.abc.AbstractRobustConnection,
    valkey: Redis,
) -> AsyncIterator[None]:
    async with cache_invalidation_consumer(settings):
        yield
