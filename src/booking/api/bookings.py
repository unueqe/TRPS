"""HTTP layer: translates requests into the scenario and errors into status codes."""

from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from booking.adapters.in_memory_repository import InMemoryBookingRepository
from booking.adapters.logging_notifier import LoggingNotifier
from booking.adapters.system_clock import SystemClock, UuidIdGenerator
from booking.domain.errors import (
    BookingTooLong,
    DomainError,
    InvalidPeriod,
    OutsideWorkingHours,
    RoomAlreadyBooked,
)
from booking.domain.models import BookingRequest, MusicianId, RoomId, TimeRange
from booking.services.booking_service import BookingService

router = APIRouter(tags=["bookings"])

_STATUS_BY_ERROR: dict[type[DomainError], int] = {
    InvalidPeriod: 422,
    OutsideWorkingHours: 422,
    BookingTooLong: 422,
    RoomAlreadyBooked: 409,
}

_repository = InMemoryBookingRepository()


class CreateBookingRequest(BaseModel):
    room_id: str = Field(min_length=1, max_length=64)
    musician_id: str = Field(min_length=1, max_length=64)
    starts_at: datetime
    ends_at: datetime


class BookingResponse(BaseModel):
    id: str
    room_id: str
    musician_id: str
    starts_at: datetime
    ends_at: datetime


@router.post("/bookings", status_code=201, response_model=BookingResponse)
async def create_booking(payload: CreateBookingRequest) -> BookingResponse:
    service = BookingService(
        repository=_repository,
        clock=SystemClock(),
        ids=UuidIdGenerator(),
        notifier=LoggingNotifier(),
    )
    try:
        request = BookingRequest(
            room_id=RoomId(payload.room_id),
            musician_id=MusicianId(payload.musician_id),
            period=TimeRange(payload.starts_at, payload.ends_at),
        )
        booking = service.create(request)
    except tuple(_STATUS_BY_ERROR) as error:
        raise HTTPException(status_code=_STATUS_BY_ERROR[type(error)], detail=str(error)) from error
    return BookingResponse(
        id=booking.id,
        room_id=booking.room_id,
        musician_id=booking.musician_id,
        starts_at=booking.period.starts_at,
        ends_at=booking.period.ends_at,
    )


@router.get("/bookings/{booking_id}", response_model=BookingResponse)
async def get_booking(booking_id: str) -> BookingResponse:
    """Retrieve a booking by ID. Not implemented yet."""
    raise HTTPException(status_code=501, detail="Not implemented yet")
