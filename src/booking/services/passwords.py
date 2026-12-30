"""Password storage and verification for local accounts."""

from secrets import token_urlsafe

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher(type=Type.ID)
_DUMMY_HASH = _hasher.hash(token_urlsafe(32))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored_hash: str | None, password: str) -> bool:
    """Run a password check even if the account was not found."""
    valid_format = bool(stored_hash and stored_hash.startswith("$argon2id$"))
    try:
        _hasher.verify(stored_hash if stored_hash and valid_format else _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return valid_format
