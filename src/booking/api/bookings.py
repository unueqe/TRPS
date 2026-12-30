"""Versioned musician booking endpoints."""

from datetime import UTC, datetime
from typing import Annotated, Self
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from booking.api.dependencies import current_musician, get_booking_service, require_roles
from booking.domain.models import (
    Actor,
    BookingId,
    BookingRequest,
    BookingStatus,
    MusicianId,
    RoomId,
    TimeRange,
)
from booking.services.booking_pages import list_bookings
from booking.services.reservations import VENUE_TIME, Reservation, Reservations

router = APIRouter(prefix="/v1/bookings", tags=["Bookings"])
Musician = Annotated[MusicianId, Depends(current_musician)]
BookingActor = Annotated[Actor, Depends(require_roles("musician", "owner"))]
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


class CancellationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str | None = Field(
        default=None, min_length=1, max_length=500, pattern=r"^[^\x00]*[^\s\x00][^\x00]*$"
    )


@router.post("/{id}/cancellation", operation_id="cancelBooking")
async def cancel_booking(
    id: UUID,
    actor: BookingActor,
    service: Service,
    payload: CancellationInput | None = None,
) -> BookingResponse:
    result = await service.cancel(
        actor, BookingId(str(id)), payload.reason if payload else None, datetime.now(UTC)
    )
    return BookingResponse.from_result(result)


class BookingPage(BaseModel):
    items: list[BookingResponse]
    next_cursor: str | None


class BookingFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mine: bool | None = None
    venue_id: UUID | None = None
    limit: int = Field(default=20, ge=1, le=100)
    cursor: str | None = Field(default=None, min_length=1, max_length=1024)


@router.get("", operation_id="listBookings")
async def booking_page(
    actor: BookingActor,
    service: Service,
    filters: Annotated[BookingFilters, Query()],
) -> BookingPage:
    items, following = await list_bookings(
        service.repository,
        actor,
        mine=filters.mine,
        venue=filters.venue_id,
        limit=filters.limit,
        cursor=filters.cursor,
    )
    return BookingPage(
        items=[BookingResponse.from_result(item) for item in items], next_cursor=following
    )


@router.get("/{id}", operation_id="getBooking")
async def get_booking(id: UUID, musician: Musician, service: Service) -> BookingResponse:
    return BookingResponse.from_result(await service.get(musician, BookingId(str(id))))
