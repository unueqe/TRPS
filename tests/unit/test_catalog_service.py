"""Catalog service rules: slot derivation, tariff validation, ownership and moderation."""

from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from booking.domain.errors import AccessDenied, InvalidTariffs, RoomNotFound
from booking.domain.models import Actor, TimeRange
from booking.domain.pricing import Tariff
from booking.ports.catalog import Rate, Row
from booking.services.catalog import moderate, require_owner, slots, validate_rates
from booking.services.reservations import VENUE_TIME

DAY = date(2030, 10, 14)
ROOM = uuid4()
OWNER = uuid4()
ACTOR_OWNER = Actor(OWNER, "owner")


class FakeCatalog:
    def __init__(
        self,
        *,
        tariffs: list[Tariff] | None = None,
        busy: list[TimeRange] | None = None,
        owner: UUID | None = OWNER,
    ) -> None:
        self.tariffs = tariffs or []
        self.busy = busy or []
        self.owner_id = owner
        self.moderated: tuple[UUID, UUID, str, str | None] | None = None

    async def schedule(
        self, room: UUID, start: datetime, end: datetime
    ) -> tuple[list[Tariff], list[TimeRange]]:
        return self.tariffs, self.busy

    async def owner(self, identifier: UUID, *, room: bool) -> UUID | None:
        return self.owner_id

    async def moderate(self, venue: UUID, actor: UUID, decision: str, reason: str | None) -> Row:
        self.moderated = (venue, actor, decision, reason)
        return {"id": venue, "status": decision}

    async def venues(self, query: str, offset: int, limit: int) -> list[Row]:  # pragma: no cover
        return []

    async def rooms(self, venue: UUID) -> list[Row]:  # pragma: no cover - protocol filler
        return []

    async def save_venue(  # pragma: no cover - protocol filler
        self, actor: UUID, venue: UUID | None, name: str, address: str
    ) -> Row:
        return {}

    async def add_room(  # pragma: no cover - protocol filler
        self, venue: UUID, name: str, equipment: str
    ) -> Row:
        return {}

    async def replace_rates(  # pragma: no cover - protocol filler
        self, room: UUID, rates: list[Rate]
    ) -> None:
        return None


def _moderated(store: FakeCatalog) -> tuple[UUID, UUID, str, str | None]:
    assert store.moderated is not None
    return store.moderated


def _at(hour: int, minute: int = 0) -> datetime:
    return datetime(2030, 10, 14, hour, minute, tzinfo=VENUE_TIME)


@pytest.mark.asyncio
async def test_slots_are_split_by_tariffs_and_busy_intervals() -> None:
    tariffs = [
        Tariff(time(8), time(12), Decimal("500")),
        Tariff(time(12), time(22), Decimal("800")),
    ]
    busy = [TimeRange(_at(10), _at(11))]
    result = await slots(FakeCatalog(tariffs=tariffs, busy=busy), ROOM, DAY)
    assert [(s.starts_at.hour, s.ends_at.hour, s.available) for s in result] == [
        (8, 10, True),
        (10, 11, False),
        (11, 12, True),
        (12, 22, True),
    ]


@pytest.mark.asyncio
async def test_slots_require_exactly_one_tariff_covering_segment() -> None:
    overlapping = [
        Tariff(time(8), time(12), Decimal("500")),
        Tariff(time(9), time(10), Decimal("1")),
    ]
    result = await slots(FakeCatalog(tariffs=overlapping), ROOM, DAY)
    assert any(not slot.available for slot in result)
    assert not any(slot.available for slot in result if slot.starts_at.hour == 9)


def test_validate_rates_accepts_ordered_non_overlapping_tariffs() -> None:
    validate_rates(
        [
            (None, Tariff(time(8), time(12), Decimal("500"))),
            ("mon", Tariff(time(12), time(18), Decimal("600"))),
            ("mon", Tariff(time(18), time(22), Decimal("800"))),
        ]
    )


@pytest.mark.parametrize(
    "rates",
    [
        [("mon", Tariff(time(12), time(12), Decimal("1")))],
        [("mon", Tariff(time(16), time(14), Decimal("1")))],
        [
            ("mon", Tariff(time(12), time(15), Decimal("1"))),
            ("mon", Tariff(time(14), time(16), Decimal("1"))),
        ],
    ],
)
def test_validate_rates_rejects_bad_order_or_overlap(rates: list[Rate]) -> None:
    with pytest.raises(InvalidTariffs):
        validate_rates(rates)


@pytest.mark.asyncio
async def test_require_owner_checks_role_presence_and_identity() -> None:
    store = FakeCatalog()
    await require_owner(store, ACTOR_OWNER)
    await require_owner(store, ACTOR_OWNER, uuid4())
    with pytest.raises(AccessDenied):
        await require_owner(store, Actor(uuid4(), "musician"))
    with pytest.raises(RoomNotFound):
        await require_owner(FakeCatalog(owner=None), ACTOR_OWNER, uuid4())
    with pytest.raises(AccessDenied):
        await require_owner(FakeCatalog(owner=uuid4()), ACTOR_OWNER, uuid4())


@pytest.mark.asyncio
async def test_moderate_checks_role_and_clears_reason_for_approval() -> None:
    store = FakeCatalog()
    moderator = Actor(uuid4(), "moderator")
    venue = uuid4()
    await moderate(store, moderator, venue, "approved", "unused")
    assert _moderated(store) == (venue, moderator.id, "approved", None)
    await moderate(store, moderator, venue, "rejected", "repair")
    assert _moderated(store) == (venue, moderator.id, "rejected", "repair")
    with pytest.raises(AccessDenied):
        await moderate(store, ACTOR_OWNER, venue, "approved", None)
