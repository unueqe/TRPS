from functools import lru_cache
from typing import Literal

from pydantic import AmqpDsn, AnyHttpUrl, Field, PostgresDsn, RedisDsn, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["debug", "info", "warning", "error"]
Environment = Literal["development", "test", "production"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="forbid",
        case_sensitive=False,
    )

    port: int = Field(default=8080, ge=1, le=65535)
    log_level: LogLevel = "info"
    environment: Environment = "development"
    cors_allowed_origins: list[str] = Field(
        default_factory=lambda data: (
            ["http://localhost:5173"] if data.get("environment") == "development" else []
        )
    )

    @field_validator("cors_allowed_origins")
    @classmethod
    def validate_origins(cls, origins: list[str]) -> list[str]:
        result = []
        for origin in origins:
            url = AnyHttpUrl(origin)
            if (
                "*" in origin
                or url.username is not None
                or url.password is not None
                or url.path != "/"
                or url.query is not None
                or url.fragment is not None
            ):
                raise ValueError("Expected an explicit HTTP(S) origin without path or credentials")
            result.append(str(url).removesuffix("/"))
        return result

    app_version: str = "0.0.0-dev"

    database_url: PostgresDsn
    jwt_secret: SecretStr = Field(min_length=32)
    payment_webhook_secret: SecretStr | None = None

    # Essential infrastructure: no defaults, like DATABASE_URL.
    broker_url: AmqpDsn
    cache_url: RedisDsn

    # Mail is a non-essential dependency used by the worker only. Defaults
    # point at the development stub; an unreachable mail server becomes a
    # retry and a dead letter, never a startup failure of the API.
    smtp_host: str = "mailpit"
    smtp_port: int = Field(default=1025, ge=1, le=65535)

    notification_max_attempts: int = Field(default=3, ge=1, le=10)
    slots_cache_ttl_seconds: int = Field(default=5, ge=0, le=300)
    processed_events_ttl_hours: int = Field(default=24, ge=1, le=168)
    processing_lease_seconds: int = Field(default=60, ge=10, le=600)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
