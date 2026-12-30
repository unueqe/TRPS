from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr

from booking.adapters.db import UnitOfWork
from booking.adapters.postgres_accounts import PostgresAccounts
from booking.api.dependencies import get_unit_of_work
from booking.services.auth_service import AuthService

router = APIRouter(prefix="/v1/auth", tags=["Auth"])


async def get_auth(
    uow: Annotated[UnitOfWork, Depends(get_unit_of_work)],
) -> AsyncIterator[AuthService]:
    async with uow.begin() as db:
        yield AuthService(PostgresAccounts(db))


Auth = Annotated[AuthService, Depends(get_auth, scope="function")]


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr = Field(max_length=254)
    password: SecretStr = Field(min_length=1, max_length=128)


class Registration(Credentials):
    display_name: str = Field(min_length=1, max_length=255, pattern=r"\S")


@router.post("/registration", status_code=201, operation_id="register")
async def register(payload: Registration, response: Response, service: Auth) -> dict[str, str]:
    actor = await service.register(
        payload.email, payload.display_name, payload.password.get_secret_value()
    )
    response.headers["Location"] = f"/v1/users/{actor.id}"
    return {
        "id": str(actor.id),
        "display_name": payload.display_name,
        "email": payload.email.lower(),
        "role": actor.role,
    }
