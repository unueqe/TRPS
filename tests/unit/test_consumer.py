"""Consumer state machine: lease, retries, dead letters and acknowledgements."""

import asyncio
import json
from typing import Any, cast

import pytest
from aio_pika.abc import AbstractChannel, AbstractIncomingMessage

from booking.adapters.rabbitmq_consumer import RabbitMqConsumer, next_delay
from booking.ports.processed_events import Claim
from booking.workers.errors import LeaseHeld, PermanentFailure, TransientFailure


class FakeMessage:
    def __init__(
        self,
        *,
        body: bytes | None = None,
        message_id: str | None = "e-1",
        routing_key: str | None = "booking.created",
        headers: dict[str, Any] | None = None,
    ) -> None:
        self.body = json.dumps({"value": 1}).encode() if body is None else body
        self.message_id = message_id
        self.routing_key = routing_key
        self.headers = headers or {}
        self.content_type = "application/json"
        self.acked = 0

    async def ack(self) -> None:
        self.acked += 1


class FakeProcessed:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.marks: dict[str, str] = {}
        self.released: list[str] = []
        self.mark_done_failure = False

    async def claim(self, event_id: str, lease_seconds: int) -> Claim:
        if self.fail:
            raise TransientFailure("store unavailable")
        if self.marks.get(event_id) == "done":
            return Claim.DONE
        if event_id in self.marks:
            return Claim.IN_PROGRESS
        self.marks[event_id] = "in_progress"
        return Claim.NEW

    async def mark_done(self, event_id: str, keep_seconds: int) -> None:
        if self.mark_done_failure:
            raise TransientFailure("store unavailable")
        self.marks[event_id] = "done"

    async def release(self, event_id: str) -> None:
        if self.fail:
            raise TransientFailure("store unavailable")
        self.released.append(event_id)
        self.marks.pop(event_id, None)


class FakeExchange:
    def __init__(self) -> None:
        self.published: list[tuple[Any, str]] = []

    async def publish(self, message: Any, routing_key: str) -> None:
        self.published.append((message, routing_key))


class FakeChannel:
    def __init__(self) -> None:
        self.default_exchange = FakeExchange()

    def published(self) -> list[tuple[Any, str]]:
        return self.default_exchange.published


class Handler:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def handle(self, routing_key: str, payload: dict[str, Any]) -> None:
        self.calls.append((routing_key, payload))
        if self.error is not None:
            raise self.error


def _consumer(
    handler: Handler,
    processed: FakeProcessed | None = None,
    *,
    max_attempts: int = 3,
) -> tuple[RabbitMqConsumer, FakeChannel]:
    channel = FakeChannel()
    consumer = RabbitMqConsumer(
        cast(AbstractChannel, channel),
        queue="booking.notifications",
        bindings=["booking.*"],
        handler=handler,
        processed=processed,
        max_attempts=max_attempts,
        prefetch=10,
        lease_seconds=60,
        keep_seconds=100,
    )
    return consumer, channel


async def _deliver(consumer: RabbitMqConsumer, message: FakeMessage) -> None:
    await consumer._on_message(cast(AbstractIncomingMessage, message))


@pytest.mark.parametrize(
    ("attempt", "limit"),
    [(0, 1.0), (1, 2.0), (2, 4.0), (3, 8.0), (10, 30.0)],
)
def test_next_delay_is_bounded(attempt: int, limit: float) -> None:
    delays = [next_delay(attempt) for _ in range(20)]
    assert all(0 <= delay <= limit for delay in delays)


async def test_successful_processing_marks_done_and_acks() -> None:
    handler, processed = Handler(), FakeProcessed()
    consumer, channel = _consumer(handler, processed)
    message = FakeMessage()

    await _deliver(consumer, message)

    assert handler.calls == [("booking.created", {"value": 1})]
    assert processed.marks == {"e-1": "done"}
    assert message.acked == 1 and channel.published() == []


async def test_duplicate_delivery_is_acknowledged_without_handling() -> None:
    handler, processed = Handler(), FakeProcessed()
    processed.marks["e-1"] = "done"
    consumer, _ = _consumer(handler, processed)
    message = FakeMessage()

    await _deliver(consumer, message)

    assert handler.calls == [] and message.acked == 1


async def test_transient_failure_releases_lease_and_republishes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def no_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    handler, processed = Handler(TransientFailure("down")), FakeProcessed()
    consumer, channel = _consumer(handler, processed)
    message = FakeMessage()

    await _deliver(consumer, message)

    assert processed.released == ["e-1"]
    assert processed.marks == {}
    assert message.acked == 1
    published, routing_key = channel.published()[0]
    assert routing_key == "booking.notifications"
    assert published.message_id == "e-1"
    assert published.headers["x-attempt"] == 1
    assert published.headers["x-original-routing-key"] == "booking.created"


async def test_transient_failure_at_last_attempt_moves_to_dlq(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def no_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    handler, processed = Handler(TransientFailure("still down")), FakeProcessed()
    consumer, channel = _consumer(handler, processed, max_attempts=3)
    message = FakeMessage(headers={"x-attempt": 2})

    await _deliver(consumer, message)

    assert processed.released == ["e-1"]
    assert message.acked == 1
    published, routing_key = channel.published()[0]
    assert routing_key == "booking.notifications.dlq"
    assert published.headers["x-attempts"] == 3
    assert published.headers["x-failure-kind"] == "TransientFailure"
    assert published.headers["x-failure-reason"] == "still down"
    assert published.headers["x-original-routing-key"] == "booking.created"
    assert "x-attempt" not in published.headers
    assert "x-failed-at" in published.headers


async def test_permanent_failure_goes_straight_to_dlq() -> None:
    handler, processed = Handler(PermanentFailure("bad recipient")), FakeProcessed()
    consumer, channel = _consumer(handler, processed)
    message = FakeMessage()

    await _deliver(consumer, message)

    assert processed.released == ["e-1"]
    assert message.acked == 1
    published, routing_key = channel.published()[0]
    assert routing_key == "booking.notifications.dlq"
    assert published.headers["x-failure-kind"] == "PermanentFailure"
    assert published.headers["x-attempts"] == 1


async def test_unclassified_failure_is_dead_lettered() -> None:
    handler, processed = Handler(KeyError("defect")), FakeProcessed()
    consumer, channel = _consumer(handler, processed)
    message = FakeMessage()

    await _deliver(consumer, message)

    assert message.acked == 1
    published, routing_key = channel.published()[0]
    assert routing_key == "booking.notifications.dlq"
    assert published.headers["x-failure-kind"] == "KeyError"


async def test_lease_held_waits_without_counting_an_attempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []

    async def record_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(asyncio, "sleep", record_sleep)
    handler, processed = Handler(), FakeProcessed()
    processed.marks["e-1"] = "in_progress"
    consumer, channel = _consumer(handler, processed)
    message = FakeMessage(headers={"x-attempt": 1})

    await _deliver(consumer, message)

    assert handler.calls == []
    assert sleeps == [60.0]
    published, _ = channel.published()[0]
    assert published.headers["x-attempt"] == 1


async def test_invalid_json_and_missing_id_are_permanent() -> None:
    handler, processed = Handler(), FakeProcessed()
    consumer, channel = _consumer(handler, processed)
    bad_json = FakeMessage(body=b"not-json")
    await _deliver(consumer, bad_json)
    not_object = FakeMessage(body=b"[]", message_id="e-2")
    await _deliver(consumer, not_object)
    no_id = FakeMessage(message_id=None)
    await _deliver(consumer, no_id)

    assert handler.calls == []
    assert [route for _, route in channel.published()] == ["booking.notifications.dlq"] * 3
    assert bad_json.acked == not_object.acked == no_id.acked == 1


async def test_dedup_store_failure_is_a_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def no_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    handler, processed = Handler(), FakeProcessed(fail=True)
    consumer, channel = _consumer(handler, processed)
    message = FakeMessage()

    await _deliver(consumer, message)

    assert handler.calls == [] and message.acked == 1
    _, routing_key = channel.published()[0]
    assert routing_key == "booking.notifications"


async def test_mark_done_failure_still_acknowledges(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    handler, processed = Handler(), FakeProcessed()
    processed.mark_done_failure = True
    consumer, channel = _consumer(handler, processed)
    message = FakeMessage()

    await _deliver(consumer, message)

    assert len(handler.calls) == 1
    assert message.acked == 1
    assert channel.published() == []


async def test_release_failure_does_not_stop_the_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def no_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    handler, processed = Handler(TransientFailure("down")), FakeProcessed(fail=True)
    consumer, channel = _consumer(handler, processed)
    message = FakeMessage()

    await _deliver(consumer, message)

    assert message.acked == 1
    _, routing_key = channel.published()[0]
    assert routing_key == "booking.notifications"


class FakeQueue:
    def __init__(self) -> None:
        self.bindings: list[str] = []
        self.cancelled: list[str] = []
        self.consumed = False

    async def bind(self, _exchange: Any, *, routing_key: str) -> None:
        self.bindings.append(routing_key)

    async def consume(self, _callback: Any) -> str:
        self.consumed = True
        return "tag-1"

    async def cancel(self, tag: str) -> None:
        self.cancelled.append(tag)


class SetupChannel:
    def __init__(self) -> None:
        self.qos: int | None = None
        self.queues: dict[str, FakeQueue] = {}
        self.declared_exchange: tuple[Any, ...] | None = None

    async def set_qos(self, *, prefetch_count: int) -> None:
        self.qos = prefetch_count

    async def declare_queue(self, name: str, **kwargs: Any) -> FakeQueue:
        queue = FakeQueue()
        self.queues[name] = queue
        return queue

    async def declare_exchange(self, *args: Any, **kwargs: Any) -> object:
        self.declared_exchange = args
        return object()


async def test_setup_declares_queue_bindings_and_prefetch() -> None:
    channel = SetupChannel()
    consumer = RabbitMqConsumer(
        cast(AbstractChannel, channel),
        queue="booking.cache-invalidation",
        bindings=["booking.created", "booking.cancelled"],
        handler=Handler(),
        processed=None,
        prefetch=7,
    )
    await consumer.setup()

    assert channel.qos == 7
    assert channel.declared_exchange
    queue = channel.queues["booking.cache-invalidation"]
    assert queue.bindings == ["booking.created", "booking.cancelled"]

    stop = asyncio.Event()
    stop.set()
    await consumer.run_until(stop)
    assert queue.consumed and queue.cancelled == ["tag-1"]


def test_lease_held_is_transient() -> None:
    assert issubclass(LeaseHeld, TransientFailure)
