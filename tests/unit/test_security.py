from uuid import uuid4

import jwt
import pytest

from booking.api.security import issue_access, verify_access
from booking.config import Settings
from booking.domain.models import Actor


def test_access(settings: Settings) -> None:
    actor = Actor(uuid4(), "musician")
    token = issue_access(actor, settings)
    assert verify_access(token, settings) == actor
    secret = settings.jwt_secret.get_secret_value()
    assert secret not in repr(settings)
    claims = jwt.decode(token, secret, algorithms=["HS256"])
    assert claims["exp"] - claims["iat"] == 900
    for field in ("sub", "role", "iat", "exp", "typ"):
        invalid = claims.copy()
        del invalid[field]
        with pytest.raises(jwt.InvalidTokenError):
            verify_access(jwt.encode(invalid, secret, algorithm="HS256"), settings)
    for change in ({"typ": "refresh"}, {"exp": 1}, {"role": "admin"}, {"exp": claims["exp"] + 1}):
        with pytest.raises(jwt.InvalidTokenError):
            verify_access(jwt.encode({**claims, **change}, secret, algorithm="HS256"), settings)
    with pytest.raises(jwt.InvalidTokenError):
        verify_access(jwt.encode(claims, "x" * 64, algorithm="HS256"), settings)
    with pytest.raises(jwt.InvalidTokenError):
        verify_access(jwt.encode(claims, secret, algorithm="HS384"), settings)
