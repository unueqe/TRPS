from pathlib import Path

import pytest
from pydantic import ValidationError

from booking.config import Settings

VALID_DATABASE_URL = "postgresql://user:secret@localhost:5432/booking"
VALID_BROKER_URL = "amqp://booking:booking@localhost:5672/"
VALID_CACHE_URL = "redis://localhost:6379/0"


def _required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("BROKER_URL", VALID_BROKER_URL)
    monkeypatch.setenv("CACHE_URL", VALID_CACHE_URL)


def test_missing_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JWT_SECRET")
    _required(monkeypatch)
    with pytest.raises(ValidationError, match="jwt_secret"):
        Settings()  # type: ignore[call-arg]


def test_defaults_are_applied(monkeypatch: pytest.MonkeyPatch) -> None:
    # arrange
    _required(monkeypatch)

    # act
    settings = Settings()  # type: ignore[call-arg]

    # assert
    assert settings.port == 8080
    assert settings.log_level == "info"
    assert settings.environment == "development"


def test_missing_database_url_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BROKER_URL", VALID_BROKER_URL)
    monkeypatch.setenv("CACHE_URL", VALID_CACHE_URL)
    with pytest.raises(ValidationError) as error:
        Settings()  # type: ignore[call-arg]

    assert "database_url" in str(error.value)


@pytest.mark.parametrize("name", ["BROKER_URL", "CACHE_URL"])
def test_missing_broker_or_cache_url_is_rejected(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    _required(monkeypatch)
    monkeypatch.delenv(name)
    with pytest.raises(ValidationError) as error:
        Settings()  # type: ignore[call-arg]
    assert name.lower() in str(error.value)


@pytest.mark.parametrize(
    ("name", "raw"),
    [
        ("SMTP_PORT", "0"),
        ("SMTP_PORT", "65536"),
        ("NOTIFICATION_MAX_ATTEMPTS", "0"),
        ("NOTIFICATION_MAX_ATTEMPTS", "11"),
        ("SLOTS_CACHE_TTL_SECONDS", "-1"),
        ("SLOTS_CACHE_TTL_SECONDS", "301"),
        ("PROCESSED_EVENTS_TTL_HOURS", "0"),
        ("PROCESSED_EVENTS_TTL_HOURS", "169"),
        ("PROCESSING_LEASE_SECONDS", "9"),
        ("PROCESSING_LEASE_SECONDS", "601"),
    ],
)
def test_async_bounds_are_validated(monkeypatch: pytest.MonkeyPatch, name: str, raw: str) -> None:
    _required(monkeypatch)
    monkeypatch.setenv(name, raw)
    with pytest.raises(ValidationError):
        Settings()  # type: ignore[call-arg]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1", 1),
        ("80", 80),
        ("8080", 8080),
        ("65535", 65535),
    ],
    ids=["min", "privileged", "default", "max"],
)
def test_port_is_parsed(monkeypatch: pytest.MonkeyPatch, raw: str, expected: int) -> None:
    _required(monkeypatch)
    monkeypatch.setenv("PORT", raw)

    assert Settings().port == expected  # type: ignore[call-arg]


@pytest.mark.parametrize(
    "raw",
    ["0", "-1", "65536", "abc", "", "8080.5"],
    ids=["zero", "negative", "above-max", "letters", "empty", "fractional"],
)
def test_invalid_port_is_rejected(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    _required(monkeypatch)
    monkeypatch.setenv("PORT", raw)

    with pytest.raises(ValidationError):
        Settings()  # type: ignore[call-arg]


@pytest.mark.parametrize("raw", ["verbose", "INFO ", "trace", "none"])
def test_unknown_log_level_is_rejected(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    _required(monkeypatch)
    monkeypatch.setenv("LOG_LEVEL", raw)

    with pytest.raises(ValidationError):
        Settings()  # type: ignore[call-arg]


def test_unknown_key_in_env_file_is_rejected(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        f"DATABASE_URL={VALID_DATABASE_URL}\nBROKER_URL={VALID_BROKER_URL}\n"
        f"CACHE_URL={VALID_CACHE_URL}\nLOG_LEVL=info\n",
        encoding="utf-8",
    )

    with pytest.raises(ValidationError, match="extra_forbidden"):
        Settings(_env_file=env_file)  # type: ignore[call-arg]


def test_unknown_environment_variable_is_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    _required(monkeypatch)
    monkeypatch.setenv("LOG_LEVL", "debug")

    assert Settings().log_level == "info"  # type: ignore[call-arg]


def test_origins(monkeypatch: pytest.MonkeyPatch) -> None:
    _required(monkeypatch)

    def origins() -> list[str]:
        return Settings().cors_allowed_origins  # type: ignore[call-arg]

    assert origins() == ["http://localhost:5173"]
    monkeypatch.setenv("ENVIRONMENT", "production")
    assert origins() == []
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", '["https://studio.example/"]')
    assert origins() == ["https://studio.example"]
    for invalid in ('["*"]', '["https://*.example"]', '["https://studio.example/path"]'):
        monkeypatch.setenv("CORS_ALLOWED_ORIGINS", invalid)
        with pytest.raises(ValidationError):
            origins()
