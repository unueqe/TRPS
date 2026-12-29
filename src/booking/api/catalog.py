from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from booking.api.dependencies import get_catalog
from booking.ports.catalog import Catalog
from booking.services.catalog import Slot, slots

router = APIRouter(prefix="/v1")
Store = Annotated[Catalog, Depends(get_catalog, scope="function")]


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
        raise HTTPException(400)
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
    id: UUID, day: Annotated[date, Query(alias="date")], store: Store
) -> list[Slot]:
    return await slots(store, id, day)
