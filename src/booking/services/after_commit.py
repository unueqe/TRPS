"""Publish only after the transaction commits."""

from booking.domain.events import DomainEvent
from booking.ports.event_bus import EventBus


class AfterCommitEventBus:
    """EventBus for a scenario: events wait until the transaction commits.

    The scenario publishes inside the transaction; nothing reaches the broker
    until the factory has committed. A rolled-back transaction drops its
    events, so there is never a notification about a booking that does not exist.
    """

    def __init__(self, target: EventBus) -> None:
        self._target = target
        self._pending: list[DomainEvent] = []

    async def publish(self, event: DomainEvent) -> None:
        self._pending.append(event)

    async def flush(self) -> None:
        pending, self._pending = self._pending, []
        for event in pending:
            await self._target.publish(event)
