"""Consumer with deduplication, retries and a dead letter queue."""

import asyncio
import json
import random
from datetime import UTC, datetime
from typing import Any, Protocol

import aio_pika
import structlog
from aio_pika.abc import AbstractChannel, AbstractIncomingMessage, AbstractQueue
from structlog.typing import FilteringBoundLogger

from booking.adapters.rabbitmq_publisher import EXCHANGE
from booking.ports.processed_events import Claim, ProcessedEvents
from booking.workers.errors import LeaseHeld, PermanentFailure, TransientFailure


class EventHandler(Protocol):
    async def handle(self, routing_key: str, payload: dict[str, Any]) -> None: ...


def next_delay(attempt: int, base: float = 1.0, cap: float = 30.0) -> float:
    """Exponential backoff with full jitter."""
    return random.uniform(0, min(cap, base * (2**attempt)))


def _kind(message: AbstractIncomingMessage) -> str:
    """The event's own routing key. A retried copy reaches the queue by the
    queue's name, so the original key travels with it in a header."""
    headers: dict[str, Any] = message.headers or {}
    return str(headers.get("x-original-routing-key") or message.routing_key)


class RabbitMqConsumer:
    def __init__(
        self,
        channel: AbstractChannel,
        queue: str,
        bindings: list[str],
        handler: EventHandler,
        processed: ProcessedEvents | None,
        max_attempts: int = 3,
        prefetch: int = 10,
        lease_seconds: int = 60,
        keep_seconds: int = 86_400,
    ) -> None:
        self._channel = channel
        self._queue_name, self._dlq_name = queue, f"{queue}.dlq"
        self._bindings = bindings
        self._handler = handler
        self._processed = processed
        self._max_attempts = max_attempts
        self._prefetch = prefetch
        self._lease = lease_seconds
        self._keep = keep_seconds
        self._queue: AbstractQueue | None = None

    async def setup(self) -> None:
        # Prefetch limits how many unacknowledged messages we hold: on a
        # restart everything we hold goes back for redelivery.
        await self._channel.set_qos(prefetch_count=self._prefetch)

        await self._channel.declare_queue(self._dlq_name, durable=True)
        queue = await self._channel.declare_queue(
            self._queue_name,
            durable=True,
            arguments={
                "x-dead-letter-exchange": "",
                "x-dead-letter-routing-key": self._dlq_name,
            },
        )
        exchange = await self._channel.declare_exchange(
            EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True
        )
        # One queue per consumer; its bindings decide which events it gets.
        for routing_key in self._bindings:
            await queue.bind(exchange, routing_key=routing_key)
        self._queue = queue

    async def run_until(self, stop: asyncio.Event) -> None:
        """Consume until the stop signal, then take no new messages.

        Unacknowledged messages go back to the queue when the channel closes
        and are redelivered.
        """
        assert self._queue is not None, "setup() must be called first"
        consumer_tag = await self._queue.consume(self._on_message)
        await stop.wait()
        await self._queue.cancel(consumer_tag)

    async def _on_message(self, message: AbstractIncomingMessage) -> None:
        log = structlog.get_logger().bind(
            event_id=message.message_id,
            routing_key=_kind(message),
            queue=self._queue_name,
        )
        raw_attempt = (message.headers or {}).get("x-attempt", 0)
        attempt = int(raw_attempt) if isinstance(raw_attempt, (int, str)) else 0

        # Everything, deduplication included, is inside the try: a failure
        # of the deduplication store is a TransientFailure like any other.
        try:
            await self._process(message, log)
        except TransientFailure as error:
            await self._retry_or_dead_letter(message, attempt, error, log)
        except PermanentFailure as error:
            # A 4xx-like failure: retrying will not help, dead letter at once.
            log.error("event_rejected_permanently", error=str(error))
            await self._to_dlq(message, attempt + 1, error)
            await message.ack()
        except Exception as error:
            # Unclassified (KeyError, TypeError...): a defect in a handler.
            # Treated as permanent: the dead letter queue keeps it for review.
            log.exception("event_failed_unexpectedly")
            await self._to_dlq(message, attempt + 1, error)
            await message.ack()
        else:
            await message.ack()

    async def _process(self, message: AbstractIncomingMessage, log: FilteringBoundLogger) -> None:
        event_id = message.message_id
        if not event_id:
            # Without it there is nothing to deduplicate by.
            raise PermanentFailure("message has no message_id")
        try:
            payload = json.loads(message.body)
        except ValueError as error:  # JSONDecodeError, invalid UTF-8
            raise PermanentFailure(f"body is not JSON: {error}") from error
        if not isinstance(payload, dict):
            raise PermanentFailure("body is not a JSON object")

        if self._processed is not None:
            claim = await self._processed.claim(event_id, lease_seconds=self._lease)
            if claim is Claim.DONE:
                log.info("event_already_processed")
                return
            if claim is Claim.IN_PROGRESS:
                # Not a duplicate to drop: the holder may have died mid-way.
                raise LeaseHeld("event is held by another delivery")

        try:
            # Bounded well below the lease: it never expires under a running handler.
            async with asyncio.timeout(self._lease / 2):
                await self._handler.handle(_kind(message), payload)
        except TimeoutError as error:
            await self._release(event_id)
            raise TransientFailure("handler timed out") from error
        except Exception:
            # Processing did not succeed: release the lease, or the retry
            # would wait for it instead of running.
            await self._release(event_id)
            raise

        if self._processed is not None:
            try:
                await self._processed.mark_done(event_id, keep_seconds=self._keep)
            except TransientFailure as error:
                # The work is done, only the mark is missing. A retry would
                # repeat the work: acknowledge and accept a rare duplicate.
                log.warning("dedup_mark_failed", error=str(error))
        log.info("event_processed")

    async def _retry_or_dead_letter(
        self,
        message: AbstractIncomingMessage,
        attempt: int,
        error: TransientFailure,
        log: FilteringBoundLogger,
    ) -> None:
        """Wait, then put a copy back; or dead letter after the last attempt.

        The wait happens inside processing: the message stays unacknowledged
        and takes a prefetch slot until the delay is over.
        """
        if isinstance(error, LeaseHeld):
            # Wait the lease out and look again; this is not a failed attempt.
            delay, next_attempt = float(self._lease), attempt
        elif attempt + 1 >= self._max_attempts:
            log.error("event_attempts_exhausted", attempts=attempt + 1, error=str(error))
            await self._to_dlq(message, attempt + 1, error)
            await message.ack()
            return
        else:
            delay, next_attempt = next_delay(attempt), attempt + 1

        log.warning("event_retry_scheduled", attempt=next_attempt, delay_s=round(delay, 2))
        await asyncio.sleep(delay)
        await self._republish(message, next_attempt)
        await message.ack()

    async def _republish(self, message: AbstractIncomingMessage, attempt: int) -> None:
        """Put a copy back into this consumer's own queue.

        Through the default exchange, straight to the queue by its name. Through
        booking.events the copy would reach every bound queue again.
        """
        await self._channel.default_exchange.publish(
            aio_pika.Message(
                body=message.body,
                message_id=message.message_id,
                content_type=message.content_type,
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                headers={
                    **(message.headers or {}),
                    "x-attempt": attempt,
                    "x-original-routing-key": _kind(message),
                },
            ),
            routing_key=self._queue_name,
        )

    async def _to_dlq(
        self, message: AbstractIncomingMessage, attempts: int, error: Exception
    ) -> None:
        """Everything needed for a manual review goes with the message."""
        # x-attempt counts retries in the working queue and is not carried over:
        # a message moved back after the fix starts from the first attempt.
        headers = {k: v for k, v in (message.headers or {}).items() if k != "x-attempt"}
        await self._channel.default_exchange.publish(
            aio_pika.Message(
                body=message.body,
                message_id=message.message_id,
                content_type=message.content_type,
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                headers={
                    **headers,
                    "x-original-routing-key": _kind(message),
                    "x-attempts": attempts,
                    "x-failure-kind": type(error).__name__,
                    "x-failure-reason": str(error)[:500],
                    "x-failed-at": datetime.now(UTC).isoformat(),
                },
            ),
            routing_key=self._dlq_name,
        )

    async def _release(self, event_id: str) -> None:
        if self._processed is None:
            return
        try:
            await self._processed.release(event_id)
        except TransientFailure as error:
            # The lease expires by itself; the retry then waits for it.
            structlog.get_logger().warning(
                "dedup_release_failed", event_id=event_id, error=str(error)
            )
