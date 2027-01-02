"""Notification handler: kinds, templates, failure classification and mail adapter."""

import smtplib
from email.message import EmailMessage
from typing import Any, cast

import pytest
from pydantic import ValidationError

from booking.adapters.smtp_mail import SmtpMail
from booking.domain.models import MusicianId
from booking.ports.musician_contacts import MusicianContacts
from booking.workers.errors import PermanentFailure, TransientFailure
from booking.workers.notifier import NotificationHandler

ALICE = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1"
ROOM = "11111111-1111-1111-1111-111111111111"


class Contacts:
    def __init__(self, email: str | None = "alice@example.com") -> None:
        self._email = email

    async def email(self, musician_id: MusicianId) -> str | None:
        return self._email if str(musician_id) == ALICE else None


class Mail:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []
        self.error: Exception | None = None

    async def send(self, to: str, subject: str, body: str) -> None:
        if self.error is not None:
            raise self.error
        self.sent.append((to, subject, body))


def _payload(**overrides: Any) -> dict[str, Any]:
    return {
        "booking_id": "00000000-0000-0000-0000-000000000001",
        "room_id": ROOM,
        "musician_id": ALICE,
        "starts_at": "2030-10-14T10:00:00+06:00",
        "ends_at": "2030-10-14T11:00:00+06:00",
        **overrides,
    }


def _handler(
    mail: Mail | None = None, email: str | None = "alice@example.com"
) -> tuple[NotificationHandler, Mail]:
    spy = mail or Mail()
    contacts = cast(MusicianContacts, Contacts(email))
    return NotificationHandler(contacts, spy), spy


async def test_created_event_sends_confirmation() -> None:
    handler, mail = _handler()
    await handler.handle("booking.created", _payload())
    assert len(mail.sent) == 1
    to, subject, body = mail.sent[0]
    assert to == "alice@example.com"
    assert subject == "Бронирование подтверждено"
    assert "10:00" in body and "11:00" in body


async def test_withdrawn_event_includes_reason() -> None:
    handler, mail = _handler()
    await handler.handle(
        "booking.withdrawn",
        _payload(reason="ремонт", withdrawn_by="bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1"),
    )
    assert len(mail.sent) == 1
    assert mail.sent[0][1] == "Бронирование снято"
    assert "ремонт" in mail.sent[0][2]


@pytest.mark.parametrize("kind", ["booking.cancelled", "booking.unknown"])
async def test_unknown_or_cancelled_kind_is_skipped(kind: str) -> None:
    handler, mail = _handler()
    await handler.handle(kind, _payload())
    assert mail.sent == []


async def test_malformed_known_payload_is_permanent() -> None:
    handler, _ = _handler()
    with pytest.raises(PermanentFailure, match="malformed payload"):
        await handler.handle("booking.created", {"booking_id": "b-1"})


async def test_unknown_musician_is_permanent() -> None:
    handler, mail = _handler(email=None)
    with pytest.raises(PermanentFailure, match="unknown musician"):
        await handler.handle("booking.created", _payload())
    assert mail.sent == []


@pytest.mark.parametrize("code", [550, 551])
async def test_5xx_recipient_refusal_is_permanent(code: int) -> None:
    mail = Mail()
    mail.error = smtplib.SMTPRecipientsRefused({"alice@example.com": (code, b"no")})
    handler, _ = _handler(mail)
    with pytest.raises(PermanentFailure, match="mail rejected"):
        await handler.handle("booking.created", _payload())


async def test_4xx_recipient_refusal_is_transient() -> None:
    mail = Mail()
    mail.error = smtplib.SMTPRecipientsRefused({"alice@example.com": (450, b"busy")})
    handler, _ = _handler(mail)
    with pytest.raises(TransientFailure, match="mail deferred"):
        await handler.handle("booking.created", _payload())


async def test_os_error_is_transient() -> None:
    mail = Mail()
    mail.error = OSError("connection refused")
    handler, _ = _handler(mail)
    with pytest.raises(TransientFailure, match="mail server unavailable"):
        await handler.handle("booking.created", _payload())


async def test_smtp_mail_sends_message(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[EmailMessage] = []

    class StubSMTP:
        def __init__(self, host: str, port: int, timeout: float) -> None:
            assert (host, port, timeout) == ("mail", 1025, 2)

        def __enter__(self) -> "StubSMTP":
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def send_message(self, message: EmailMessage) -> None:
            sent.append(message)

    monkeypatch.setattr(smtplib, "SMTP", StubSMTP)
    await SmtpMail("mail", 1025).send("to@example.com", "Тема", "Текст")
    assert len(sent) == 1
    assert sent[0]["To"] == "to@example.com"
    assert sent[0]["From"] == "noreply@booking.example"
    assert sent[0]["Subject"] == "Тема"
    assert "Текст" in sent[0].get_content()


def test_payload_models_reject_invalid_uuid() -> None:
    from booking.workers.notifier import BookingCreatedPayload

    with pytest.raises(ValidationError):
        BookingCreatedPayload.model_validate(_payload(room_id="not-a-uuid"))
