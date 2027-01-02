"""Cache interface. Cache data is a copy of database data."""

from typing import Any, Protocol


class Cache(Protocol):
    """Copies of database data. A failure is a miss, never an error."""

    async def get(self, key: str) -> Any | None: ...
    async def set(self, key: str, value: Any, ttl: int) -> None: ...
    async def delete(self, *keys: str) -> None: ...
