from unittest.mock import Mock

import pytest

from booking.services import passwords


def test_argon2id_round_trip() -> None:
    encoded = passwords.hash_password("demo")
    assert encoded.startswith("$argon2id$")
    assert encoded != passwords.hash_password("demo")
    assert passwords.verify_password(encoded, "demo")
    assert not passwords.verify_password(encoded, "incorrect")
    assert not passwords.verify_password("$argon2id$broken", "demo")


def test_missing_account_checks_dummy_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    spy = Mock()
    monkeypatch.setattr(passwords, "_hasher", spy)
    assert not passwords.verify_password(None, "demo")
    spy.verify.assert_called_once_with(passwords._DUMMY_HASH, "demo")


def test_window_and_sources() -> None:
    from fastapi import HTTPException

    from booking.api.rate_limit import LoginLimiter

    limiter = LoginLimiter()
    for _ in range(5):
        limiter.check("first", 0)
    limiter.check("second", 59)
    with pytest.raises(HTTPException):
        limiter.check("first", 59)
    limiter.check("first", 60)
