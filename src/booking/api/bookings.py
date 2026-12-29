"""Versioned musician booking endpoints."""

from typing import Annotated, Self
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict

from booking.api.dependencies import current_musician, get_booking_service
from booking.domain.models import (
    BookingId,
    BookingRequest,
    BookingStatus,
    MusicianId,
    RoomId,
    TimeRange,
)
from booking.services.reservations import VENUE_TIME, Reservation, Reservations

router = APIRouter(prefix="/v1/bookings", tags=["Bookings"])
Musician = Annotated[MusicianId, Depends(current_musician)]
Service = Annotated[Reservations, Depends(get_booking_service, scope="function")]


class CreateBookingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    room_id: UUID
    starts_at: AwareDatetime
    ends_at: AwareDatetime


class BookingResponse(CreateBookingRequest):
    id: UUID
    musician_id: UUID
    status: BookingStatus
    amount: str | None
    room_name: str
    contact_info: str | None

    @classmethod
    def from_result(cls, result: Reservation) -> Self:
        b = result.booking
        return cls(
            id=UUID(b.id),
            room_id=UUID(b.room_id),
            musician_id=UUID(b.musician_id),
            starts_at=b.period.starts_at.astimezone(VENUE_TIME),
            ends_at=b.period.ends_at.astimezone(VENUE_TIME),
            status=b.status,
            amount=format(b.payment.amount, ".2f") if b.payment else None,
            room_name=result.room.name,
            contact_info=result.room.contact,
        )


@router.post("", status_code=201, operation_id="createBooking")
async def create_booking(
    payload: CreateBookingRequest,
    response: Response,
    musician: Musician,
    service: Service,
    idempotency_key: Annotated[UUID | None, Header()] = None,
) -> BookingResponse:
    request = BookingRequest(
        RoomId(str(payload.room_id)), musician, TimeRange(payload.starts_at, payload.ends_at)
    )
    result = await service.create(request, idempotency_key)
    if result.repeated:
        response.status_code = 200
    else:
        response.headers["Location"] = f"/v1/bookings/{result.booking.id}"
    return BookingResponse.from_result(result)


@router.get("/{id}", operation_id="getBooking")
async def get_booking(id: UUID, musician: Musician, service: Service) -> BookingResponse:
    return BookingResponse.from_result(await service.get(musician, BookingId(str(id))))
