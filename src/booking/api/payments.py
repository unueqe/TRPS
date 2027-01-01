import hmac
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from booking.api.bookings import Musician, Service
from booking.config import Settings, get_settings
from booking.domain.errors import InvalidWebhook
from booking.domain.models import BookingId
from booking.services.payments import confirm, initiate

router = APIRouter(prefix="/v1", tags=["Payments"])


class Payment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    booking_id: UUID
    transaction_id: str = Field(min_length=1, max_length=255)
    amount: str = Field(pattern=r"^(0|[1-9][0-9]{0,7})\.[0-9]{2}$")


@router.post("/bookings/{id}/payment", operation_id="startPayment")
async def start_payment(
    id: UUID, musician: Musician, service: Service, request: Request
) -> Payment:
    if await request.body():
        raise HTTPException(422)
    payment = await initiate(service.repository, BookingId(str(id)), musician)
    assert payment.transaction_id
    return Payment(
        booking_id=id, transaction_id=payment.transaction_id, amount=format(payment.amount, ".2f")
    )


@router.post("/webhooks/payment", operation_id="confirmPayment")
async def confirm_payment(
    request: Request, settings: Annotated[Settings, Depends(get_settings)], service: Service
) -> dict[str, str]:
    secret = settings.payment_webhook_secret
    if not secret or not secret.get_secret_value().strip():
        raise InvalidWebhook
    body = await request.body()
    supplied = request.headers.get("X-Payment-Signature", "").encode()
    expected = hmac.digest(secret.get_secret_value().encode(), body, "sha256").hex().encode()
    if not hmac.compare_digest(supplied, expected):
        raise InvalidWebhook
    try:
        payload = Payment.model_validate_json(body)
    except ValidationError as exc:
        raise InvalidWebhook from exc
    identifier = BookingId(str(payload.booking_id))
    await confirm(
        service.repository,
        identifier,
        payload.transaction_id,
        Decimal(payload.amount),
        datetime.now(UTC),
    )
    return {"booking_id": identifier, "status": "paid"}
