"""Mail over SMTP. smtplib blocks, so it runs in a thread: the worker's loop stays free."""

import asyncio
import smtplib
from email.message import EmailMessage


class SmtpMail:
    def __init__(self, host: str, port: int, sender: str = "noreply@booking.example") -> None:
        self._host, self._port, self._sender = host, port, sender

    async def send(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["Subject"], message["From"], message["To"] = subject, self._sender, to
        message.set_content(body)
        await asyncio.to_thread(self._send, message)

    def _send(self, message: EmailMessage) -> None:
        # Raises OSError subclasses: refused connection, timeout, unknown host
        # and every smtplib.SMTPException.
        with smtplib.SMTP(self._host, self._port, timeout=2) as smtp:
            smtp.send_message(message)
