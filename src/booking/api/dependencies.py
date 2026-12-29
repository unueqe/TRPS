"""Composition root: the single place where implementations are chosen.

It belongs to the delivery layer: it wires FastAPI dependencies,
and domain/ and services/ must not know about the framework.
"""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from booking.adapters.db import UnitOfWork
from booking.adapters.logging_notifier import LoggingNotifier
from booking.adapters.postgres_booking_details import PostgresBookingDetails
from booking.adapters.postgres_booking_repository import PostgresBookingRepository
from booking.adapters.postgres_catalog import PostgresCatalog
from booking.adapters.system_clock import SystemClock, UuidIdGenerator
from booking.domain.errors import AccessDenied
from booking.domain.models import Actor, MusicianId
from booking.ports.catalog import Catalog
from booking.services.booking_service import BookingService
from booking.services.policies import policy_for
from booking.services.reservations import Reservations


async def current_actor() -> Actor:
    """Fail closed until the token verifier is wired in step 5."""
    raise HTTPException(401, headers={"WWW-Authenticate": "Bearer"})


async def current_musician(actor: Annotated[Actor, Depends(current_actor)]) -> MusicianId:
    if actor.role != "musician":
        raise AccessDenied
    return MusicianId(str(actor.id))


async def get_unit_of_work(request: Request) -> UnitOfWork:
    return UnitOfWork(request.app.state.pool)


async def get_catalog(
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> AsyncIterator[Catalog]:
    async with uow.begin() as connection:
        yield PostgresCatalog(connection)


async def get_booking_service(
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> AsyncIterator[Reservations]:
    """Build the scenario with a PostgreSQL-backed repository.

    The transaction boundary is here, around the whole scenario:
    storage must not open transactions of its own.
    """
    async with uow.begin() as connection:
        repository = PostgresBookingRepository(connection)
        creator = BookingService(
            repository=repository,
            clock=SystemClock(),
            ids=UuidIdGenerator(),
            notifier=LoggingNotifier(),
            policy_for=policy_for,
        )
        yield Reservations(creator, repository, PostgresBookingDetails(connection))
