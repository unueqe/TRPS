"""Composition root: the single place where implementations are chosen.

It belongs to the delivery layer: it wires FastAPI dependencies,
and domain/ and services/ must not know about the framework.
"""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends

from booking.adapters.in_memory_repository import InMemoryBookingRepository
from booking.adapters.logging_notifier import LoggingNotifier
from booking.adapters.system_clock import SystemClock, UuidIdGenerator
from booking.config import Settings, get_settings
from booking.services.booking_service import BookingService
from booking.services.policies import policy_for


@lru_cache
def _repository() -> InMemoryBookingRepository:
    """Single instance: in-memory storage must survive between requests."""
    return InMemoryBookingRepository()


def get_booking_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> BookingService:
    """Build the scenario with the implementations chosen for this process."""
    return BookingService(
        repository=_repository(),
        clock=SystemClock(),
        ids=UuidIdGenerator(),
        notifier=LoggingNotifier(),
        policy_for=policy_for,
    )
