"""Booking endpoint. Written the straightforward way, to be refactored."""

import smtplib
import uuid
from datetime import UTC, datetime
from email.message import EmailMessage

from fastapi import APIRouter, HTTPException

router = APIRouter(tags=["bookings"])

# Storage: module-level dictionary
_BOOKINGS: dict[str, dict] = {}

SMTP_HOST = "localhost"
SMTP_PORT = 1025


@router.post("/bookings", status_code=201)
async def create_booking(payload: dict) -> dict:
    # Parse input data
    if "seat_id" not in payload or not payload["seat_id"]:
        raise HTTPException(status_code=422, detail="seat_id is required")
    if "user_id" not in payload or not payload["user_id"]:
        raise HTTPException(status_code=422, detail="user_id is required")
    if "starts_at" not in payload or "ends_at" not in payload:
        raise HTTPException(
            status_code=422, detail="starts_at and ends_at are required"
        )

    seat_id = str(payload["seat_id"])
    user_id = str(payload["user_id"])
    try:
        starts_at = datetime.fromisoformat(
            str(payload["starts_at"]).replace("Z", "+00:00")
        )
        ends_at = datetime.fromisoformat(
            str(payload["ends_at"]).replace("Z", "+00:00")
        )
    except ValueError:
        raise HTTPException(
            status_code=422, detail="bad datetime format") from None

    # Rules
    if ends_at <= starts_at:
        raise HTTPException(
            status_code=422, detail="ends_at must be after starts_at"
        )
    if (ends_at - starts_at).total_seconds() < 1800:
        raise HTTPException(
            status_code=422, detail="booking is shorter than 30 minutes"
        )

    if seat_id.startswith("room"):
        if (ends_at - starts_at).total_seconds() > 10800:
            raise HTTPException(
                status_code=422, detail="meeting room: 3 hours max"
            )
        if starts_at.hour < 9 or ends_at.hour > 20:
            raise HTTPException(
                status_code=422, detail="meeting room: 9 to 20"
            )
        if (starts_at - datetime.now(UTC)).total_seconds() < 3600:
            raise HTTPException(
                status_code=422, detail="meeting room: book 1 hour ahead"
            )
    else:
        if (ends_at - starts_at).total_seconds() > 28800:
            raise HTTPException(status_code=422, detail="desk: 8 hours max")
        if starts_at.hour < 8 or ends_at.hour > 22:
            raise HTTPException(status_code=422, detail="desk: 8 to 22")

    if starts_at < datetime.now(UTC):
        raise HTTPException(status_code=422, detail="cannot book in the past")

    # Conflict
    for existing in _BOOKINGS.values():
        if existing["seat_id"] != seat_id:
            continue
        other_start = datetime.fromisoformat(existing["starts_at"])
        other_end = datetime.fromisoformat(existing["ends_at"])
        if starts_at < other_end and other_start < ends_at:
            raise HTTPException(
                status_code=409, detail=f"seat {seat_id} is taken"
            )

    # Save
    booking_id = str(uuid.uuid4())
    _BOOKINGS[booking_id] = {
        "id": booking_id,
        "seat_id": seat_id,
        "user_id": user_id,
        "starts_at": starts_at.isoformat(),
        "ends_at": ends_at.isoformat(),
        "created_at": datetime.now(UTC).isoformat(),
    }

    # Notification
    message = EmailMessage()
    message["Subject"] = "Booking confirmed"
    message["From"] = "noreply@coworking.example"
    message["To"] = f"{user_id}@example.com"
    message.set_content(
        f"You have booked seat {seat_id} "
        f"from {starts_at.strftime('%d.%m.%Y %H:%M')} "
        f"to {ends_at.strftime('%H:%M')}."
    )
    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=2) as smtp:
            smtp.send_message(message)
    except OSError:
        pass  # Email failed - not a reason to reject the booking

    # Response
    return {
        "id": booking_id,
        "seat_id": seat_id,
        "user_id": user_id,
        "starts_at": starts_at.isoformat(),
        "ends_at": ends_at.isoformat(),
    }


@router.get("/bookings/{booking_id}")
async def get_booking(booking_id: str) -> dict:
    if booking_id not in _BOOKINGS:
        raise HTTPException(status_code=404, detail="not found")
    booking = _BOOKINGS[booking_id]
    return {k: v for k, v in booking.items() if k != "created_at"}
