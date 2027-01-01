import asyncio
from dataclasses import dataclass
from hashlib import sha256
from secrets import token_urlsafe
from typing import Protocol
from uuid import UUID

from booking.domain.errors import InvalidCredentials, InvalidSession
from booking.domain.models import Actor
from booking.services.passwords import hash_password, verify_password


class Accounts(Protocol):
    async def store(self, digest: str, account: UUID) -> None: ...
    async def consume(self, digest: str, account: UUID | None) -> Actor | None: ...
    async def register(self, email: str, name: str, encoded: str) -> Actor: ...
    async def lookup(self, email: str) -> tuple[Actor, str] | None: ...


@dataclass
class AuthService:
    accounts: Accounts

    async def register(self, email: str, name: str, password: str) -> Actor:
        encoded = await asyncio.to_thread(hash_password, password)
        return await self.accounts.register(email.lower(), name, encoded)

    async def authenticate(self, email: str, password: str) -> Actor:
        record = await self.accounts.lookup(email.lower())
        valid = await asyncio.to_thread(verify_password, record[1] if record else None, password)
        if not valid or not record:
            raise InvalidCredentials
        return record[0]

    async def start(self, actor: Actor) -> str:
        raw = token_urlsafe(48)
        await self.accounts.store(sha256(raw.encode()).hexdigest(), actor.id)
        return raw

    async def consume(self, raw: str, account: UUID | None = None) -> Actor:
        actor = await self.accounts.consume(sha256(raw.encode()).hexdigest(), account)
        if actor is None:
            raise InvalidSession
        return actor
