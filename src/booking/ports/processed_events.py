"""Deduplication store for delivered events."""

from enum import Enum
from typing import Protocol


class Claim(Enum):
    NEW = "new"  # this delivery holds the lease now
    IN_PROGRESS = "in_progress"  # someone else holds it, or held it and died
    DONE = "done"  # processed already: a repeat delivery


class ProcessedEvents(Protocol):
    """Deduplication store. Unlike Cache, a failure raises TransientFailure.

    Not a copy of the database data, unlike everything else in Valkey
    at this point: a named exception, see async-decisions.md.
    """

    async def claim(self, event_id: str, lease_seconds: int) -> Claim:
        """Take the lease in one operation, or report who has the event."""
        ...

    async def mark_done(self, event_id: str, keep_seconds: int) -> None: ...

    async def release(self, event_id: str) -> None:
        """Drop the lease after a failure, so that the retry is not blocked."""
        ...
