from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator

from booking.adapters.db import UnitOfWork
from booking.adapters.postgres_accounts import PostgresAccounts
from booking.api.dependencies import current_actor, get_unit_of_work
from booking.api.rate_limit import limit_login
from booking.api.security import TTL, issue_access
from booking.config import Settings, get_settings
from booking.domain.models import Actor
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

    @field_validator("password")
    @classmethod
    def nonblank(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("Blank password")
        return value


class Registration(Credentials):
    @field_validator("display_name")
    @classmethod
    def valid_name(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("NUL is not allowed")
        return value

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


Config = Annotated[Settings, Depends(get_settings)]


class Refresh(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refresh_token: SecretStr = Field(min_length=1, max_length=512)


class Tokens(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "Bearer"
    expires_in: int = TTL


async def pair(
    actor: Actor, service: AuthService, settings: Settings, response: Response
) -> Tokens:
    response.headers["Cache-Control"] = "no-store"
    return Tokens(
        access_token=issue_access(actor, settings), refresh_token=await service.start(actor)
    )


@router.post("/token", operation_id="issueTokens", dependencies=[Depends(limit_login)])
async def login(
    payload: Credentials, service: Auth, settings: Config, response: Response
) -> Tokens:
    actor = await service.authenticate(payload.email, payload.password.get_secret_value())
    return await pair(actor, service, settings, response)


@router.post("/refresh", operation_id="refreshTokens")
async def refresh(payload: Refresh, service: Auth, settings: Config, response: Response) -> Tokens:
    actor = await service.consume(payload.refresh_token.get_secret_value())
    return await pair(actor, service, settings, response)


@router.post("/logout", operation_id="logout", status_code=204)
async def logout(
    payload: Refresh, actor: Annotated[Actor, Depends(current_actor)], service: Auth
) -> None:
    await service.consume(payload.refresh_token.get_secret_value(), actor.id)
