"""Hand-written test doubles. Conformance to the protocols is checked by mypy."""

from datetime import datetime

from booking.domain.models import BookingId, MusicianId


class FixedClock:
    """Stub: returns the moment given to it."""

    def __init__(self, moment: datetime) -> None:
        self._moment = moment

    def now(self) -> datetime:
        return self._moment


class SequentialIds:
    """Stub: predictable identifiers b-1, b-2, …"""

    def __init__(self) -> None:
        self._counter = 0

    def next_id(self) -> BookingId:
        self._counter += 1
        return BookingId(f"b-{self._counter}")


class SpyNotifier:
    """Spy: records calls so that the test can assert on them."""

    def __init__(self) -> None:
        self.notified: list[tuple[MusicianId, BookingId]] = []

    def booking_created(self, musician_id: MusicianId, booking_id: BookingId) -> None:
        self.notified.append((musician_id, booking_id))


class FailingNotifier:
    """Stub for the failure path: the channel is unavailable."""

    def booking_created(self, musician_id: MusicianId, booking_id: BookingId) -> None:
        raise RuntimeError("notification channel is down")
