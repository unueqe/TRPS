from pathlib import Path
from uuid import UUID

import asyncpg

from booking.domain.errors import DuplicateResource
from booking.domain.models import Actor

_STORE = Path(__file__).with_name("store_session.sql").read_text()
_CONSUME = Path(__file__).with_name("consume_session.sql").read_text()


class PostgresAccounts:
    def __init__(self, db: asyncpg.Connection) -> None:
        self.db = db

    async def register(self, email: str, name: str, encoded: str) -> Actor:
        row = await self.db.fetchrow(
            """
            INSERT INTO users(id,email,display_name,password_hash,role)
            VALUES(gen_random_uuid(),$1,$2,$3,'musician')
            ON CONFLICT(email) DO NOTHING RETURNING id,role
        """,
            email,
            name,
            encoded,
        )
        if not row:
            raise DuplicateResource
        return Actor(row["id"], row["role"])

    async def lookup(self, email: str) -> tuple[Actor, str] | None:
        row = await self.db.fetchrow(
            "SELECT id,role,password_hash FROM users WHERE email=$1", email
        )
        return (Actor(row["id"], row["role"]), row["password_hash"]) if row else None

    async def store(self, digest: str, account: UUID) -> None:
        await self.db.execute(_STORE, digest, account)

    async def consume(self, digest: str, account: UUID | None) -> Actor | None:
        row = await self.db.fetchrow(_CONSUME, digest, account)
        return Actor(row["id"], row["role"]) if row else None
