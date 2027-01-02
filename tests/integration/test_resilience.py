"""Idempotency, retries, dead letters and failure of dependencies."""

import json
from dataclasses import dataclass, field
from typing import Any, cast
from uuid import UUID

import aio_pika
import pytest
from aio_pika.abc import AbstractIncomingMessage
from httpx import AsyncClient

from booking.adapters.rabbitmq_consumer import RabbitMqConsumer
from booking.adapters.rabbitmq_publisher import RabbitMqEventBus
from booking.adapters.valkey_processed_events import ValkeyProcessedEvents
from booking.config import Settings
from booking.domain.models import Actor
from tests.integration.helpers import SpyMail, wait_until
from tests.support import future_slot

pytestmark = pytest.mark.integration

ALICE = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1"
ROOM = "11111111-1111-1111-1111-111111111111"


@dataclass
class FakeMessage:
    body: bytes
    message_id: str | None
    routing_key: str
    headers: dict[str, Any] = field(default_factory=dict)
    content_type: str = "application/json"
    acked: int = 0

    async def ack(self) -> None:
        self.acked += 1


def _payload(**overrides: Any) -> dict[str, Any]:
    return {
        "booking_id": "00000000-0000-0000-0000-000000000001",
        "room_id": ROOM,
        "musician_id": ALICE,
        "starts_at": "2030-10-14T10:00:00+06:00",
        "ends_at": "2030-10-14T11:00:00+06:00",
        **overrides,
    }


def _message(
    payload: dict[str, Any],
    *,
    event_id: str,
    routing_key: str = "booking.created",
    attempt: int | None = 0,
) -> FakeMessage:
    headers: dict[str, Any] = {"event_type": "BookingCreated"}
    if attempt is not None:
        headers["x-attempt"] = attempt
    return FakeMessage(
        body=json.dumps(payload).encode(),
        message_id=event_id,
        routing_key=routing_key,
        headers=headers,
    )


async def _deliver(consumer: RabbitMqConsumer, message: FakeMessage) -> None:
    await consumer._on_message(cast(AbstractIncomingMessage, message))


async def _dlq_message(broker: aio_pika.abc.AbstractRobustConnection) -> Any:
    channel = await broker.channel()
    queue = await channel.declare_queue("booking.notifications.dlq", durable=True)
    return await queue.get(no_ack=True, fail=False)


async def test_duplicate_delivery_sends_one_notification(
    notification_consumer: RabbitMqConsumer,
    spy_mail: SpyMail,
) -> None:
    event = _payload()
    await _deliver(notification_consumer, _message(event, event_id="e-1"))
    await _deliver(notification_consumer, _message(event, event_id="e-1"))
    assert len(spy_mail.sent) == 1


async def test_different_events_both_processed(
    notification_consumer: RabbitMqConsumer,
    spy_mail: SpyMail,
    valkey: Any,
) -> None:
    await _deliver(notification_consumer, _message(_payload(), event_id="e-1"))
    await _deliver(notification_consumer, _message(_payload(), event_id="e-2"))
    assert len(spy_mail.sent) == 2
    assert await valkey.get("processed:e-1") == b"done"
    assert await valkey.ttl("processed:e-1") > 0


async def test_failed_processing_is_retried_not_deduplicated(
    notification_consumer: RabbitMqConsumer,
    spy_mail: SpyMail,
    processed_events: ValkeyProcessedEvents,
) -> None:
    event = _payload()
    spy_mail.fail()
    failed = _message(event, event_id="e-3")
    await _deliver(notification_consumer, failed)
    assert failed.acked == 1
    assert spy_mail.sent == []

    spy_mail.recover()
    await _deliver(notification_consumer, _message(event, event_id="e-3", attempt=1))
    assert len(spy_mail.sent) == 1
    assert await processed_events.claim("e-3", 60) is not None


async def test_crash_mid_processing_does_not_lose_the_event(
    notification_consumer: RabbitMqConsumer,
    spy_mail: SpyMail,
    processed_events: ValkeyProcessedEvents,
    valkey: Any,
) -> None:
    await processed_events.claim("e-4", lease_seconds=1)

    async def lease_expired() -> bool:
        return not await valkey.exists("processed:e-4")

    await wait_until(lease_expired, timeout=3.0)
    await _deliver(notification_consumer, _message(_payload(), event_id="e-4"))
    assert len(spy_mail.sent) == 1


async def test_cancellation_is_skipped_not_dead_lettered(
    notification_consumer: RabbitMqConsumer,
    spy_mail: SpyMail,
    broker: aio_pika.abc.AbstractRobustConnection,
    valkey: Any,
) -> None:
    message = _message(_payload(), event_id="e-cancel", routing_key="booking.cancelled")
    await _deliver(notification_consumer, message)
    assert spy_mail.sent == []
    assert await _dlq_message(broker) is None
    assert await valkey.get("processed:e-cancel") == b"done"


async def test_withdrawal_tells_the_musician_why(
    notification_consumer: RabbitMqConsumer,
    spy_mail: SpyMail,
    processed_events: ValkeyProcessedEvents,
) -> None:
    event = _payload(
        reason="ремонт",
        withdrawn_by="bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1",
    )
    await _deliver(
        notification_consumer,
        _message(event, event_id="e-withdraw", routing_key="booking.withdrawn"),
    )
    assert len(spy_mail.sent) == 1
    assert spy_mail.sent[0][1] == "Бронирование снято"
    assert "ремонт" in spy_mail.sent[0][2]
    assert await processed_events.claim("e-withdraw", 60) is not None


async def test_permanent_failure_dead_letters_with_context(
    notification_consumer: RabbitMqConsumer,
    spy_mail: SpyMail,
    broker: aio_pika.abc.AbstractRobustConnection,
    valkey: Any,
) -> None:
    message = _message({"booking_id": "broken"}, event_id="e-permanent")
    await _deliver(notification_consumer, message)
    assert message.acked == 1
    assert spy_mail.sent == []
    assert not await valkey.exists("processed:e-permanent")

    dlq = await _dlq_message(broker)
    assert dlq is not None
    headers = dlq.headers
    assert headers["x-original-routing-key"] == "booking.created"
    assert headers["x-attempts"] == 1
    assert headers["x-failure-kind"] == "PermanentFailure"
    assert "malformed payload" in headers["x-failure-reason"]
    assert headers["x-failed-at"]
    assert "x-attempt" not in headers


async def test_transient_failure_exhausts_attempts_and_dead_letters(
    notification_consumer: RabbitMqConsumer,
    spy_mail: SpyMail,
    broker: aio_pika.abc.AbstractRobustConnection,
    valkey: Any,
) -> None:
    spy_mail.fail()
    message = _message(_payload(), event_id="e-exhausted", attempt=2)
    await _deliver(notification_consumer, message)
    assert message.acked == 1
    assert not await valkey.exists("processed:e-exhausted")

    dlq = await _dlq_message(broker)
    assert dlq is not None
    headers = dlq.headers
    assert headers["x-original-routing-key"] == "booking.created"
    assert headers["x-attempts"] == 3
    assert headers["x-failure-kind"] == "TransientFailure"
    assert "mail server unavailable" in headers["x-failure-reason"]
    assert headers["x-failed-at"]


async def test_broker_failure_does_not_break_booking(
    api: AsyncClient,
    actors: list[Actor],
    test_app: object,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bus = RabbitMqEventBus("amqp://booking:booking@127.0.0.1:1/")
    monkeypatch.setattr(test_app.state, "event_bus", bus)  # type: ignore[attr-defined]
    actors.append(Actor(UUID(ALICE), "musician"))
    response = await api.post(
        "bookings",
        json={"room_id": ROOM, **future_slot(days=5, hour=17, duration_hours=1)},
    )
    assert response.status_code == 201
    await bus.close()
