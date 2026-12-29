"""Test gateway. Retrying initiation never assigns a second transaction."""

from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from booking.domain.errors import BookingNotFound, InvalidWebhook, StateConflict
from booking.domain.models import BookingId, BookingStatus, MusicianId, PaymentInfo
from booking.ports.repository import BookingRepository


async def initiate(
    repo: BookingRepository, identifier: BookingId, musician: MusicianId
) -> PaymentInfo:
    booking = await repo.lock(identifier)
    if booking is None or booking.musician_id != musician:
        raise BookingNotFound
    if booking.status != BookingStatus.CREATED or booking.payment is None:
        raise StateConflict
    if booking.payment.transaction_id:
        return booking.payment
    payment = replace(booking.payment, transaction_id=str(uuid4()))
    await repo.save_payment(replace(booking, payment=payment))
    return payment


async def confirm(
    repo: BookingRepository, identifier: BookingId, transaction: str, amount: Decimal, now: datetime
) -> None:
    booking = await repo.lock(identifier)
    if booking is None:
        raise InvalidWebhook
    if booking.status != BookingStatus.CREATED:
        raise StateConflict
    payment = booking.payment
    if payment is None or payment.transaction_id != transaction or payment.amount != amount:
        raise InvalidWebhook
    paid = replace(booking, status=BookingStatus.PAID, payment=replace(payment, paid_at=now))
    await repo.save_payment(paid)
