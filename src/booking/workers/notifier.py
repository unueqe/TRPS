"""Worker process: python -m booking.workers.notifier.

Two consumers, each with its own queue and channel: notifications and cache
invalidation. Separate queues keep them independent - slow mail retries do not
delay cache invalidation.
"""

import asyncio
import signal
import smtplib
from datetime import datetime
from typing import Any, ClassVar, Protocol
from uuid import UUID

import aio_pika
import structlog
from pydantic import BaseModel, ValidationError
from redis.asyncio import Redis

from booking.adapters.db import create_pool
from booking.adapters.postgres_musician_contacts import PostgresMusicianContacts
from booking.adapters.rabbitmq_consumer import RabbitMqConsumer
from booking.adapters.smtp_mail import SmtpMail
from booking.adapters.valkey_cache import ValkeyCache
from booking.adapters.valkey_processed_events import ValkeyProcessedEvents
from booking.config import get_settings
from booking.domain.models import MusicianId
from booking.logging import configure_logging
from booking.ports.musician_contacts import MusicianContacts
from booking.workers.cache_invalidator import (
    CACHE_INVALIDATION_BINDINGS,
    CacheInvalidationHandler,
)
from booking.workers.errors import PermanentFailure, TransientFailure


class BookingCreatedPayload(BaseModel):
    booking_id: UUID
    room_id: UUID
    musician_id: UUID
    starts_at: datetime
    ends_at: datetime


class BookingWithdrawnPayload(BookingCreatedPayload):
    reason: str
    withdrawn_by: str


class Mail(Protocol):
    async def send(self, to: str, subject: str, body: str) -> None: ...


class NotificationHandler:
    """Mail for the event kinds it knows. Other kinds are skipped, not rejected:
    the queue is bound to booking.*, so new kinds arrive here too."""

    _PAYLOADS: ClassVar[dict[str, type[BookingCreatedPayload]]] = {
        "booking.created": BookingCreatedPayload,
        "booking.withdrawn": BookingWithdrawnPayload,
        # booking.cancelled is absent on purpose: the musician cancelled themselves.
    }

    def __init__(self, contacts: MusicianContacts, mail: Mail) -> None:
        self._contacts = contacts
        self._mail = mail

    async def handle(self, routing_key: str, payload: dict[str, Any]) -> None:
        model = self._PAYLOADS.get(routing_key)
        if model is None:
            # A kind this handler does not notify about: not a failure.
            structlog.get_logger().info("event_kind_not_notified", routing_key=routing_key)
            return

        try:
            event = model.model_validate(payload)
        except ValidationError as error:
            # Malformed payload of a known kind: a retry will not change it.
            raise PermanentFailure(f"malformed payload: {error}") from error

        address = await self._contacts.email(MusicianId(str(event.musician_id)))
        if address is None:
            raise PermanentFailure(f"unknown musician {event.musician_id}")

        try:
            await self._mail.send(address, _subject(event), _body(event))
        except smtplib.SMTPRecipientsRefused as error:
            # Caught before OSError: every smtplib error is an OSError.
            # 5xx for the address is permanent; 4xx is temporary.
            codes = [code for code, _ in error.recipients.values()]
            if all(code >= 500 for code in codes):
                raise PermanentFailure(f"mail rejected: {error}") from error
            raise TransientFailure(f"mail deferred: {error}") from error
        except OSError as error:
            # Refused connection, timeout, unknown host, SMTP errors.
            raise TransientFailure(f"mail server unavailable: {error}") from error


def _subject(event: BookingCreatedPayload) -> str:
    if isinstance(event, BookingWithdrawnPayload):
        return "Бронирование снято"
    return "Бронирование подтверждено"


def _body(event: BookingCreatedPayload) -> str:
    period = f"зал {event.room_id}, {event.starts_at:%d.%m.%Y %H:%M}-{event.ends_at:%H:%M}"
    if isinstance(event, BookingWithdrawnPayload):
        return f"Владелец снял вашу бронь ({period}). Причина: {event.reason}."
    return f"Вы забронировали {period}."


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.environment)

    connection = await aio_pika.connect_robust(str(settings.broker_url))
    valkey = Redis.from_url(str(settings.cache_url))
    pool = await create_pool(settings)

    notifications = RabbitMqConsumer(
        channel=await connection.channel(),
        queue="booking.notifications",
        bindings=["booking.*"],
        handler=NotificationHandler(
            contacts=PostgresMusicianContacts(pool),
            mail=SmtpMail(settings.smtp_host, settings.smtp_port),
        ),
        processed=ValkeyProcessedEvents(valkey),  # sending mail is not idempotent
        max_attempts=settings.notification_max_attempts,
        prefetch=10,
        lease_seconds=settings.processing_lease_seconds,
        keep_seconds=settings.processed_events_ttl_hours * 3600,
    )
    invalidation = RabbitMqConsumer(
        channel=await connection.channel(),
        queue="booking.cache-invalidation",
        bindings=CACHE_INVALIDATION_BINDINGS,
        handler=CacheInvalidationHandler(ValkeyCache(valkey)),
        processed=None,  # deleting a key twice is harmless
        prefetch=10,
    )
    for consumer in (notifications, invalidation):
        await consumer.setup()

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signal_name in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signal_name, stop.set)

    try:
        # Both stop taking new messages; anything unacknowledged is redelivered.
        await asyncio.gather(notifications.run_until(stop), invalidation.run_until(stop))
    finally:
        await connection.close()
        await valkey.aclose()
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
