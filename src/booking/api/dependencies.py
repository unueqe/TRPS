"""Composition root: the single place where implementations are chosen.

It belongs to the delivery layer: it wires FastAPI dependencies,
and domain/ and services/ must not know about the framework.
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request

from booking.adapters.db import UnitOfWork
from booking.adapters.postgres_booking_details import PostgresBookingDetails
from booking.adapters.postgres_booking_repository import PostgresBookingRepository
from booking.adapters.postgres_catalog import PostgresCatalog
from booking.adapters.system_clock import SystemClock, UuidIdGenerator
from booking.api.security import verify_access
from booking.config import Settings, get_settings
from booking.domain.errors import AccessDenied
from booking.domain.models import Actor, MusicianId
from booking.ports.cache import Cache
from booking.ports.catalog import Catalog
from booking.ports.event_bus import EventBus
from booking.services.after_commit import AfterCommitEventBus
from booking.services.booking_service import BookingService
from booking.services.policies import policy_for
from booking.services.reservations import Reservations
from booking.services.slot_query import SlotQuery

_WITHOUT_ACCESS_TOKEN = {
    ("GET", "/health"),
    ("GET", "/version"),
    ("GET", "/v1/venues"),
    ("GET", "/v1/rooms"),
    ("GET", "/v1/rooms/{id}/slots"),
    ("POST", "/v1/auth/registration"),
    ("POST", "/v1/auth/token"),
    ("POST", "/v1/auth/refresh"),  # Requires the session token.
    ("POST", "/v1/webhooks/payment"),  # Requires a gateway signature.
}


async def authenticate_request(
    request: Request, settings: Annotated[Settings, Depends(get_settings)]
) -> Actor | None:
    if (request.method, request.scope["route"].path) in _WITHOUT_ACCESS_TOKEN:
        return None
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() == "bearer" and token:
        try:
            return verify_access(token, settings)
        except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError):
            pass
    raise HTTPException(401, headers={"WWW-Authenticate": "Bearer"})


async def current_actor(actor: Annotated[Actor | None, Depends(authenticate_request)]) -> Actor:
    if actor is None:
        raise HTTPException(401, headers={"WWW-Authenticate": "Bearer"})
    return actor


def require_roles(*allowed: str) -> Callable[..., Awaitable[Actor]]:
    async def check(actor: Annotated[Actor, Depends(current_actor)]) -> Actor:
        if actor.role not in allowed:
            raise AccessDenied
        return actor

    return check


async def current_musician(
    actor: Annotated[Actor, Depends(require_roles("musician"))],
) -> MusicianId:
    return MusicianId(str(actor.id))


async def get_unit_of_work(request: Request) -> UnitOfWork:
    return UnitOfWork(request.app.state.pool)


async def get_catalog(
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> AsyncIterator[Catalog]:
    async with uow.begin() as connection:
        yield PostgresCatalog(connection)


async def get_event_bus(request: Request) -> EventBus:
    bus: EventBus = request.app.state.event_bus
    return bus


async def get_cache(request: Request) -> Cache:
    cache: Cache = request.app.state.cache
    return cache


async def get_slot_query(
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    settings: Annotated[Settings, Depends(get_settings)],
    cache: Annotated[Cache, Depends(get_cache)],
) -> AsyncIterator[SlotQuery]:
    """Build cache-aside slot listing over the request transaction."""
    async with uow.begin() as connection:
        yield SlotQuery(PostgresCatalog(connection), cache, settings.slots_cache_ttl_seconds)


async def get_booking_service(
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
    bus: Annotated[EventBus, Depends(get_event_bus)],
) -> AsyncIterator[Reservations]:
    """Build the scenario with a PostgreSQL-backed repository.

    The transaction boundary is here, around the whole scenario:
    storage must not open transactions of its own. Events are collected
    while the transaction is open and published only after it commits.
    """
    events = AfterCommitEventBus(bus)
    async with uow.begin() as connection:
        repository = PostgresBookingRepository(connection)
        creator = BookingService(
            repository=repository,
            clock=SystemClock(),
            ids=UuidIdGenerator(),
            events=events,
            policy_for=policy_for,
        )
        yield Reservations(creator, repository, PostgresBookingDetails(connection), events)
    # Leaving the block has committed the transaction. An exception in the
    # scenario would have rolled it back and skipped this line.
    await events.flush()
