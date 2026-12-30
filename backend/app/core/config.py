"""Application settings, read from environment variables and backend/.env."""

from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from pydantic import Field, PostgresDsn, RedisDsn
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
    # No defaults: a missing URL must stop startup, not connect somewhere unexpected.
    database_url: PostgresDsn = Field(repr=False)
    redis_url: RedisDsn = Field(repr=False)

    # How often to look for outbox events. Mostly determines how fast changes spread.
    outbox_poll_seconds: float = Field(default=0.5, gt=0)
    # How often to compare versions with PostgreSQL, in case an event was lost.
    reconcile_seconds: float = Field(default=30, gt=0)
    # SDKs give up on a stream after 45 silent seconds, so this must stay well below that.
    heartbeat_seconds: float = Field(default=15, gt=0, le=20)


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, loading them on first use."""
    return Settings()
