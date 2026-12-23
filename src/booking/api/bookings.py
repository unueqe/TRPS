"""HTTP layer: translates requests into the scenario and errors into status codes."""
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from booking.api.dependencies import get_booking_service
from booking.domain.errors import (
    BookingTooLong,
    DomainError,
    InvalidPeriod,
    OutsideWorkingHours,
    SeatAlreadyBooked,
)
from booking.domain.models import (
    BookingRequest,
    MusicianId,
    SeatId,
    TimeRange,
)
from booking.services.booking_service import BookingService

router = APIRouter(tags=["bookings"])

_STATUS_BY_ERROR: dict[type[DomainError], int] = {
    InvalidPeriod: 422,
    OutsideWorkingHours: 422,
    BookingTooLong: 422,
    SeatAlreadyBooked: 409,
}


class CreateBookingRequest(BaseModel):
    seat_id: str = Field(min_length=1, max_length=64)
    musician_id: str = Field(min_length=1, max_length=64)
    starts_at: datetime
    ends_at: datetime


class BookingResponse(BaseModel):
    id: str
    seat_id: str
    musician_id: str
    starts_at: datetime
    ends_at: datetime


@router.post("/bookings", status_code=201, response_model=BookingResponse)
async def create_booking(
    payload: CreateBookingRequest,
    service: Annotated[BookingService, Depends(get_booking_service)],
) -> BookingResponse:
    try:
        request = BookingRequest(
            seat_id=SeatId(payload.seat_id),
            musician_id=MusicianId(payload.musician_id),
            period=TimeRange(payload.starts_at, payload.ends_at),
        )
        booking = service.create(request)
    except tuple(_STATUS_BY_ERROR) as error:
        raise HTTPException(
            status_code=_STATUS_BY_ERROR[type(error)], detail=str(error)
        ) from error
    return BookingResponse(
        id=booking.id,
        seat_id=booking.seat_id,
        musician_id=booking.musician_id,
        starts_at=booking.period.starts_at,
        ends_at=booking.period.ends_at,
    )


@router.get("/bookings/{booking_id}", response_model=BookingResponse)
async def get_booking(
    booking_id: str,
    service: Annotated[BookingService, Depends(get_booking_service)],
) -> BookingResponse:
    """Retrieve a booking by ID.
    
    Note: This endpoint requires the service to have a method to fetch bookings.
    For now, it's a placeholder that will be implemented when the repository
    interface is extended with a `get_by_id` method.
    """
    raise HTTPException(status_code=501, detail="Not implemented yet")
