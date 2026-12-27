from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import asyncpg
import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from testcontainers.community.postgres import PostgresContainer

from booking.adapters.in_memory_repository import InMemoryBookingRepository
from booking.adapters.logging_notifier import LoggingNotifier
from booking.adapters.system_clock import SystemClock, UuidIdGenerator
from booking.api.dependencies import get_booking_service
from booking.app import create_app
from booking.config import Settings
from booking.services.booking_service import BookingService
from booking.services.policies import policy_for

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TEST_DATABASE_URL = "postgresql://test:test@localhost:5432/test"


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
        log_level="warning",
        app_version="0.0.0-test",
        database_url=TEST_DATABASE_URL,  # type: ignore[arg-type]
    )


@pytest.fixture
def client(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    async def _create_pool(_settings: Settings) -> _PoolStub:
        return _PoolStub()

    monkeypatch.setattr("booking.app.create_pool", _create_pool)
    app = create_app(settings=settings)
    service = BookingService(
        repository=InMemoryBookingRepository(),
        clock=SystemClock(),
        ids=UuidIdGenerator(),
        notifier=LoggingNotifier(),
        policy_for=policy_for,
    )
    app.dependency_overrides[get_booking_service] = lambda: service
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
