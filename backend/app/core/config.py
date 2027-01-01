"""Application settings, read from environment variables and backend/.env."""

from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet
from pydantic import Field, PostgresDsn, RedisDsn, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class AppEnvironment(StrEnum):
    """Where this backend runs. Unrelated to the environments customers create."""

    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class LogFormat(StrEnum):
    TEXT = "text"
    JSON = "json"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CONFIGMESH_",
        env_file=BACKEND_DIR / ".env",
        frozen=True,
        # A rejected database URL may contain a password, so keep it out of errors.
        hide_input_in_errors=True,
    )

    app_env: AppEnvironment = AppEnvironment.DEVELOPMENT
    log_level: LogLevel = LogLevel.INFO
    # text is easier to read, json easier to search and process.
    log_format: LogFormat = LogFormat.TEXT
    # No defaults: a missing URL must stop startup, not connect somewhere unexpected.
    database_url: PostgresDsn = Field(repr=False)
    redis_url: RedisDsn = Field(repr=False)

    # How often to look for outbox events. Mostly determines how fast changes spread.
    outbox_poll_seconds: float = Field(default=0.5, gt=0)
    # How often to compare versions with PostgreSQL, in case an event was lost.
    reconcile_seconds: float = Field(default=30, gt=0)
    # SDKs give up on a stream after 45 silent seconds, so this must stay well below that.
    heartbeat_seconds: float = Field(default=15, gt=0, le=20)

    # How often to report connected SDKs. Reports are shown for up to 30 seconds.
    report_seconds: float = Field(default=5, gt=0, le=10)

    # How long a login lasts.
    session_hours: float = Field(default=12, gt=0, le=24 * 30)
    # For sensitive flag values, separated by commas. The first key encrypts. Saved
    # versions are permanent, so a key that has been used must stay in the list.
    encryption_keys: SecretStr = SecretStr("")

    @field_validator("encryption_keys")
    @classmethod
    def _check_encryption_keys(cls, value: SecretStr) -> SecretStr:
        for key in split_keys(value):
            try:
                Fernet(key)
            except ValueError:
                raise ValueError("must contain keys made by 'python -m app.cli new-key'") from None
        return value


def split_keys(value: SecretStr) -> list[str]:
    return [key.strip() for key in value.get_secret_value().split(",") if key.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, loading them on first use."""
    return Settings()
