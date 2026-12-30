import asyncio
from dataclasses import dataclass
from typing import Protocol

from booking.domain.errors import InvalidCredentials
from booking.domain.models import Actor
from booking.services.passwords import hash_password, verify_password


class Accounts(Protocol):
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
