"""Composition root: the single place where implementations are chosen.

It belongs to the delivery layer: it wires FastAPI dependencies,
and domain/ and services/ must not know about the framework.
"""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request

from booking.adapters.db import UnitOfWork
from booking.adapters.logging_notifier import LoggingNotifier
from booking.adapters.postgres_booking_repository import PostgresBookingRepository
from booking.adapters.system_clock import SystemClock, UuidIdGenerator
from booking.services.booking_service import BookingService
from booking.services.policies import policy_for


async def get_unit_of_work(request: Request) -> UnitOfWork:
    return UnitOfWork(request.app.state.pool)


async def get_booking_service(
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> AsyncIterator[BookingService]:
    """Build the scenario with a PostgreSQL-backed repository.

    The transaction boundary is here, around the whole scenario:
    storage must not open transactions of its own.
    """
    async with uow.begin() as connection:
        yield BookingService(
            repository=PostgresBookingRepository(connection),
            clock=SystemClock(),
            ids=UuidIdGenerator(),
            notifier=LoggingNotifier(),
            policy_for=policy_for,
        )
