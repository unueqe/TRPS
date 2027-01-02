"""Read musician e-mail addresses from PostgreSQL for the notifier."""

from uuid import UUID

import asyncpg

from booking.domain.models import MusicianId
from booking.workers.errors import TransientFailure


class PostgresMusicianContacts:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def email(self, musician_id: MusicianId) -> str | None:
        try:
            async with self._pool.acquire() as connection:
                value: str | None = await connection.fetchval(
                    "SELECT email FROM users WHERE id=$1", UUID(musician_id)
                )
        except (
            asyncpg.exceptions.PostgresError,
            asyncpg.exceptions.InterfaceError,
            OSError,
        ) as error:
            # The directory is temporarily unavailable: retry, do not dead-letter.
            raise TransientFailure("musician directory unavailable") from error
        return value
