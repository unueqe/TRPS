"""Publishing with confirmations. All three durability settings are required."""

import asyncio
import json
from dataclasses import asdict
from datetime import datetime
from typing import Any

import aio_pika
import structlog

from booking.domain.events import DomainEvent

EXCHANGE = "booking.events"


def _to_payload(event: DomainEvent) -> dict[str, Any]:
    """The event's fields as JSON values. routing_key is a ClassVar, not a
    field: it travels as the message's routing key, not in the body."""
    return {
        name: value.isoformat() if isinstance(value, datetime) else value
        for name, value in asdict(event).items()
    }


def _to_message(event: DomainEvent) -> aio_pika.Message:
    """Build a durable message with the publisher-assigned event id."""
    return aio_pika.Message(
        body=json.dumps(_to_payload(event)).encode(),
        content_type="application/json",
        message_id=event.event_id,
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        headers={"event_type": type(event).__name__},
    )


class RabbitMqEventBus:
    """Publishes domain events to a durable topic exchange.

    Connects on first use: the API must start and serve without the broker.
    A broker failure is logged and swallowed — a booking is more important
    than its notification.
    """

    def __init__(self, url: str) -> None:
        self._url = url
        self._connection: aio_pika.abc.AbstractRobustConnection | None = None
        self._exchange: aio_pika.abc.AbstractExchange | None = None

    async def close(self) -> None:
        """Called on shutdown (lifespan in the API, finally in the worker)."""
        if self._connection is not None:
            await self._connection.close()
            self._connection = None
            self._exchange = None

    async def publish(self, event: DomainEvent) -> None:
        try:
            # A dead broker must not stall the request.
            async with asyncio.timeout(2):
                exchange = await self._ensure_exchange()
                await exchange.publish(_to_message(event), routing_key=event.routing_key)
        except (aio_pika.exceptions.AMQPError, OSError, TimeoutError) as error:
            structlog.get_logger().error(
                "event_publish_failed", event_id=event.event_id, error=str(error)
            )
            return
        structlog.get_logger().info(
            "event_published", event_id=event.event_id, routing_key=event.routing_key
        )

    async def _ensure_exchange(self) -> aio_pika.abc.AbstractExchange:
        if self._exchange is None:
            connection = await aio_pika.connect_robust(self._url)
            try:
                channel = await connection.channel()  # publisher confirms are on by default
                exchange = await channel.declare_exchange(
                    EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True
                )
            except Exception:
                await connection.close()
                raise
            self._connection = connection
            self._exchange = exchange
        return self._exchange
