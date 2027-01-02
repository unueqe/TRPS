import secrets
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import time
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import asyncpg
import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from testcontainers.community.postgres import PostgresContainer

from booking.adapters.in_memory_repository import InMemoryBookingRepository
from booking.adapters.system_clock import SystemClock, UuidIdGenerator
from booking.api.dependencies import authenticate_request, get_booking_service, get_unit_of_work
from booking.app import create_app
from booking.config import Settings
from booking.domain.models import Actor, Booking, BookingId, MusicianId, RoomId
from booking.domain.pricing import Tariff
from booking.ports.booking_details import RoomDetails
from booking.services.booking_service import BookingService
from booking.services.policies import policy_for
from booking.services.reservations import Reservations
from tests.doubles import SpyEventBus

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TEST_DATABASE_URL = "postgresql://test:test@localhost:5432/test"


class _Details:
    def __init__(self) -> None:
        self.keys: dict[tuple[MusicianId, UUID], tuple[str, BookingId]] = {}

    async def room(self, room: RoomId, *, active: bool) -> RoomDetails:
        return RoomDetails("Studio", None)

    async def tariffs(self, room: RoomId, weekday: int) -> list[Tariff]:
        return [Tariff(time(8), time(18), Decimal(500)), Tariff(time(18), time(22), Decimal(800))]

    async def lock_key(self, musician: MusicianId, key: UUID) -> tuple[str, BookingId] | None:
        return self.keys.get((musician, key))

    async def remember(self, booking: Booking, key: UUID, fingerprint: str) -> None:
        self.keys[booking.musician_id, key] = (fingerprint, booking.id)


class _PoolStub:
    """A pool for API tests that do not touch PostgreSQL."""

    async def close(self) -> None:
        return None


def alembic_config(database_url: str) -> Config:
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


@pytest.fixture
def settings() -> Settings:
    return Settings(
        environment="test",
        cors_allowed_origins=["http://localhost:5173"],
        jwt_secret=SecretStr(secrets.token_hex(32)),
        log_level="warning",
        app_version="0.0.0-test",
        database_url=TEST_DATABASE_URL,  # type: ignore[arg-type]
        broker_url="amqp://booking:booking@localhost:5672/",  # type: ignore[arg-type]
        cache_url="redis://localhost:6379/0",  # type: ignore[arg-type]
        # Old synchronous API scenarios exercise PostgreSQL directly; the
        # cache is tested with a real Valkey in tests/integration/test_cache.py.
        slots_cache_ttl_seconds=0,
    )


@pytest.fixture
def client(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    async def _create_pool(_settings: Settings) -> _PoolStub:
        return _PoolStub()

    monkeypatch.setattr("booking.app.create_pool", _create_pool)
    app = create_app(settings=settings)
    repository = InMemoryBookingRepository()
    venue = UUID("dddddddd-dddd-dddd-dddd-ddddddddddd1")
    repository.owners[venue] = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1")
    repository.venues[RoomId("11111111-1111-1111-1111-111111111111")] = venue
    events = SpyEventBus()
    service = BookingService(
        repository=repository,
        clock=SystemClock(),
        ids=UuidIdGenerator(),
        events=events,
        policy_for=policy_for,
    )
    reservations = Reservations(service, repository, _Details(), events)
    app.state.repository = repository
    app.state.events = events
    app.dependency_overrides[get_booking_service] = lambda: reservations
    app.dependency_overrides[authenticate_request] = lambda: Actor(
        UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1"), "musician"
    )
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def postgres_container() -> Iterator[PostgresContainer]:
    """One container per test session: starting it costs seconds."""
    with PostgresContainer("postgres:17-alpine", driver=None) as container:
        yield container


@pytest.fixture(scope="session")
def migrated_database_url(postgres_container: PostgresContainer) -> str:
    """Apply migrations once; every test sees the same schema."""
    url = postgres_container.get_connection_url()
    command.upgrade(alembic_config(url), "head")
    return url


@pytest_asyncio.fixture(scope="session")
async def pool(migrated_database_url: str) -> AsyncIterator[asyncpg.Pool]:
    created = await asyncpg.create_pool(migrated_database_url, min_size=1, max_size=4)
    try:
        yield created
    finally:
        await created.close()


@pytest_asyncio.fixture
async def connection(pool: asyncpg.Pool) -> AsyncIterator[asyncpg.Connection]:
    """Isolation by rollback: microseconds instead of recreating the database."""
    async with pool.acquire() as acquired:
        transaction = acquired.transaction()
        await transaction.start()
        try:
            yield acquired
        finally:
            await transaction.rollback()


@pytest_asyncio.fixture
async def seeded(connection: asyncpg.Connection) -> asyncpg.Connection:
    """Users, venues, rooms and tariffs the repository tests rely on."""
    for seed in sorted((PROJECT_ROOT / "seeds").glob("*.sql")):
        await connection.execute(seed.read_text(encoding="utf-8"))
    return connection


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("JWT_SECRET", secrets.token_hex(32))


@pytest.fixture
def actors(test_app: FastAPI) -> list[Actor]:
    identities: list[Actor] = []

    async def actor(request: Request) -> Actor | None:
        return identities[-1] if identities else None

    test_app.dependency_overrides[authenticate_request] = actor
    return identities


@pytest.fixture
def test_app(settings: Settings, seeded: asyncpg.Connection) -> FastAPI:
    class TestTransaction:
        @asynccontextmanager
        async def begin(self) -> AsyncIterator[asyncpg.Connection]:
            async with seeded.transaction():
                yield seeded

    app = create_app(settings)
    app.dependency_overrides[get_unit_of_work] = TestTransaction

    return app


@pytest_asyncio.fixture
async def api(test_app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=test_app), base_url="http://test/v1/"
    ) as client:
        try:
            yield client
        finally:
            # ASGITransport does not run lifespan; release network clients here.
            await test_app.state.event_bus.close()
            await test_app.state.redis.aclose()
