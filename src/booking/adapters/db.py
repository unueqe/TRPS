"""Database connection pool and transaction boundaries."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asyncpg

from booking.config import Settings
from booking.domain.errors import StorageUnavailable


async def create_pool(settings: Settings) -> asyncpg.Pool:
    """Create the connection pool.

    command_timeout is mandatory: a query without a limit can occupy
    a pooled connection indefinitely, and a few such queries exhaust
    the pool while liveness checks still pass.
    """
    return await asyncpg.create_pool(
        dsn=str(settings.database_url),
        min_size=2,
        max_size=10,
        command_timeout=5.0,
    )


class UnitOfWork:
    """Owns the transaction. The scenario decides its boundaries, not storage."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    @asynccontextmanager
    async def begin(self) -> AsyncIterator[asyncpg.Connection]:
        try:
            async with self._pool.acquire() as connection, connection.transaction():
                yield connection
        except (
            asyncpg.exceptions.PostgresConnectionError,
            asyncpg.exceptions.OperatorInterventionError,
            asyncpg.exceptions.InterfaceError,
            asyncpg.exceptions.TooManyConnectionsError,
            OSError,
            TimeoutError,
        ) as error:
            raise StorageUnavailable from error
