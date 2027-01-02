"""Read access to the e-mail address of a musician."""

from typing import Protocol

from booking.domain.models import MusicianId


class MusicianContacts(Protocol):
    async def email(self, musician_id: MusicianId) -> str | None: ...
