from time import time
from uuid import UUID, uuid4

import jwt

from booking.config import Settings
from booking.domain.models import Actor

TTL = 900


def issue_access(actor: Actor, settings: Settings) -> str:
    now = int(time())
    return jwt.encode(
        {
            "typ": "access",
            "sub": str(actor.id),
            "role": actor.role,
            "iat": now,
            "exp": now + TTL,
            "jti": str(uuid4()),
        },
        settings.jwt_secret.get_secret_value(),
        algorithm="HS256",
    )


def verify_access(token: str, settings: Settings) -> Actor:
    claims = jwt.decode(
        token,
        settings.jwt_secret.get_secret_value(),
        algorithms=["HS256"],
        options={"require": ["typ", "sub", "role", "iat", "exp"]},
    )
    if claims["typ"] != "access" or claims["role"] not in ("musician", "owner", "moderator"):
        raise jwt.InvalidTokenError
    start, end = claims["iat"], claims["exp"]
    if type(start) is not int or type(end) is not int or not 0 < end - start <= TTL:
        raise jwt.InvalidTokenError
    return Actor(UUID(claims["sub"]), claims["role"])
