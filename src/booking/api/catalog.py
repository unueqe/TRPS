from datetime import date, time
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from booking.api.dependencies import get_catalog, get_slot_query, require_roles
from booking.domain.models import Actor
from booking.domain.pricing import Tariff
from booking.ports.catalog import Catalog, Rate
from booking.services.catalog import Slot, moderate, require_owner, validate_rates
from booking.services.slot_query import SlotQuery

router = APIRouter(prefix="/v1")
Store = Annotated[Catalog, Depends(get_catalog, scope="function")]
SlotList = Annotated[SlotQuery, Depends(get_slot_query, scope="function")]


class Venue(BaseModel):
    id: UUID
    name: str
    address: str
    status: str


class Room(BaseModel):
    id: UUID
    venue_id: UUID
    name: str
    equipment: str
    is_active: bool


class VenuePage(BaseModel):
    items: list[Venue]
    page: int
    limit: int
    has_more: bool


@router.get("/venues", operation_id="listVenues")
async def venues(
    store: Store,
    query: Annotated[str, Query(max_length=255)] = "",
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> VenuePage:
    offset = (page - 1) * limit
    if offset > 2**63 - 1 or "\x00" in query:
        # No PostgreSQL row can match this offset or contain a NUL byte.
        return VenuePage(items=[], page=page, limit=limit, has_more=False)
    rows = await store.venues(query, offset, limit + 1)
    return VenuePage(
        items=[Venue.model_validate(r) for r in rows[:limit]],
        page=page,
        limit=limit,
        has_more=len(rows) > limit,
    )


@router.get("/rooms", operation_id="listRooms")
async def rooms(venue_id: UUID, store: Store) -> list[Room]:
    return [Room.model_validate(r) for r in await store.rooms(venue_id)]


@router.get("/rooms/{id}/slots", operation_id="listSlots")
async def list_slots(
    id: UUID,
    day: Annotated[str, Query(alias="date", pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")],
    query: SlotList,
) -> list[Slot]:
    try:
        parsed = date.fromisoformat(day)
    except ValueError as exc:
        raise HTTPException(422) from exc
    return await query.on(id, parsed)


Owner = Annotated[Actor, Depends(require_roles("owner"))]
Moderator = Annotated[Actor, Depends(require_roles("moderator"))]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("*")
    @classmethod
    def reject_nul(cls, value: str | None) -> str | None:
        if value is not None and "\x00" in value:
            raise ValueError("NUL is not allowed")
        return value


class VenueInput(Input):
    name: str = Field(min_length=1, max_length=255)
    address: str = Field(min_length=1, max_length=500)


class RoomInput(Input):
    name: str = Field(min_length=1, max_length=255)
    equipment: str = Field(default="", max_length=2000)


ClockText = Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]


class RateInput(Input):
    weekday: Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"] | None
    starts_at: ClockText
    ends_at: ClockText
    amount: str = Field(pattern=r"^(0|[1-9][0-9]{0,7})\.[0-9]{2}$")


@router.post("/venues", status_code=201, operation_id="createVenue")
async def create_venue(data: VenueInput, response: Response, actor: Owner, store: Store) -> Venue:
    await require_owner(store, actor)
    venue = Venue.model_validate(await store.save_venue(actor.id, None, data.name, data.address))
    response.headers["Location"] = f"/v1/venues/{venue.id}"
    return venue


@router.put("/venues/{id}", operation_id="updateVenue")
async def update_venue(id: UUID, data: VenueInput, actor: Owner, store: Store) -> Venue:
    await require_owner(store, actor, id)
    return Venue.model_validate(await store.save_venue(actor.id, id, data.name, data.address))


@router.post("/venues/{id}/rooms", status_code=201, operation_id="createRoom")
async def create_room(
    id: UUID, data: RoomInput, response: Response, actor: Owner, store: Store
) -> Room:
    await require_owner(store, actor, id)
    room = Room.model_validate(await store.add_room(id, data.name, data.equipment))
    response.headers["Location"] = f"/v1/rooms/{room.id}"
    return room


@router.put("/rooms/{id}/tariffs", operation_id="replaceTariffs")
async def replace_tariffs(
    id: UUID, data: list[RateInput], actor: Owner, store: Store
) -> list[RateInput]:
    await require_owner(store, actor, id, room=True)
    if not data or any(rate.amount == "0.00" for rate in data):
        raise HTTPException(422)
    rates: list[Rate] = [
        (
            r.weekday,
            Tariff(
                time.fromisoformat(r.starts_at), time.fromisoformat(r.ends_at), Decimal(r.amount)
            ),
        )
        for r in data
    ]
    validate_rates(rates)
    await store.replace_rates(id, rates)
    return data


class ModerationInput(Input):
    decision: Literal["approved", "rejected"]
    reason: str | None = Field(default=None, min_length=1, max_length=500)

    @model_validator(mode="after")
    def require_reason(self) -> "ModerationInput":
        if self.decision == "rejected" and not self.reason:
            raise ValueError("reason is required for rejection")
        return self


@router.post("/venues/{id}/moderation", operation_id="moderateVenue")
async def moderate_venue(id: UUID, data: ModerationInput, actor: Moderator, store: Store) -> Venue:
    return Venue.model_validate(await moderate(store, actor, id, data.decision, data.reason))
