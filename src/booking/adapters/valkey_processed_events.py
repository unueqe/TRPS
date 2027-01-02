"""Processed-event marks in Valkey. A failure raises; it is never a miss."""

import structlog
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as CacheConnectionError
from redis.exceptions import TimeoutError as CacheTimeoutError

from booking.ports.processed_events import Claim
from booking.workers.errors import TransientFailure

# The same client errors as in valkey_cache.py; here they are re-raised, not swallowed.
_FAILURES = (CacheConnectionError, CacheTimeoutError)

LEASE, DONE = b"in_progress", b"done"


class ValkeyProcessedEvents:
    def __init__(self, client: Redis) -> None:
        self._client = client

    @staticmethod
    def _key(event_id: str) -> str:
        return f"processed:{event_id}"

    async def claim(self, event_id: str, lease_seconds: int) -> Claim:
        key = self._key(event_id)
        try:
            # Check-and-set in one operation: splitting it introduces a race.
            if await self._client.set(key, LEASE, ex=lease_seconds, nx=True):
                return Claim.NEW
            state = await self._client.get(key)
        except _FAILURES as error:
            raise _unavailable(error) from error
        # None means the lease expired between the two calls: look again later.
        return Claim.DONE if state == DONE else Claim.IN_PROGRESS

    async def mark_done(self, event_id: str, keep_seconds: int) -> None:
        try:
            await self._client.set(self._key(event_id), DONE, ex=keep_seconds)
        except _FAILURES as error:
            raise _unavailable(error) from error

    async def release(self, event_id: str) -> None:
        try:
            await self._client.delete(self._key(event_id))
        except _FAILURES as error:
            raise _unavailable(error) from error


def _unavailable(error: Exception) -> TransientFailure:
    # Without deduplication the handler might act twice: do not process,
    # retry later. A duplicate is worse than a delay.
    structlog.get_logger().error("dedup_store_unavailable", error=str(error))
    return TransientFailure("deduplication store unavailable")
