from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import BACKEND_DIR, AppEnvironment, LogLevel, Settings

VALID_URL = "postgresql+psycopg://user:s3cret@localhost:5433/configmesh"
VALID_REDIS_URL = "redis://:s3cret@localhost:6380/0"


def load(env_file: Path | None = None) -> Settings:
    """Load settings without reading the developer's own .env file."""
    return Settings(_env_file=env_file)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("APP_ENV", "LOG_LEVEL", "DATABASE_URL", "HEARTBEAT_SECONDS", "ENCRYPTION_KEYS"):
        monkeypatch.delenv(f"CONFIGMESH_{name}", raising=False)
    monkeypatch.setenv("CONFIGMESH_REDIS_URL", VALID_REDIS_URL)


def test_reads_environment_and_applies_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONFIGMESH_DATABASE_URL", VALID_URL)
    settings = load()
    assert str(settings.database_url) == VALID_URL
    assert settings.app_env is AppEnvironment.DEVELOPMENT
    assert settings.log_level is LogLevel.INFO


def test_missing_database_url_is_rejected() -> None:
    with pytest.raises(ValidationError, match="database_url"):
        load()


def test_missing_redis_url_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONFIGMESH_DATABASE_URL", VALID_URL)
    monkeypatch.delenv("CONFIGMESH_REDIS_URL")
    with pytest.raises(ValidationError, match="redis_url"):
        load()


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("APP_ENV", "prod"),
        ("LOG_LEVEL", "LOUD"),
        ("LOG_FORMAT", "xml"),
        ("DATABASE_URL", "mysql://user:s3cret@localhost/configmesh"),
        ("REDIS_URL", "http://user:s3cret@localhost"),
        ("HEARTBEAT_SECONDS", "60"),
        ("ENCRYPTION_KEYS", "s3cret"),
        ("SESSION_HOURS", "0"),
    ],
)
def test_invalid_value_is_rejected_without_leaking_it(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv("CONFIGMESH_DATABASE_URL", VALID_URL)
    monkeypatch.setenv(f"CONFIGMESH_{name}", value)
    with pytest.raises(ValidationError) as error:
        load()
    assert name.lower() in str(error.value)
    assert "s3cret" not in str(error.value)


def test_password_is_not_in_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONFIGMESH_DATABASE_URL", VALID_URL)
    assert "s3cret" not in repr(load())


def test_real_environment_overrides_env_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"CONFIGMESH_DATABASE_URL={VALID_URL}\nCONFIGMESH_LOG_LEVEL=DEBUG\n")
    assert load(env_file).log_level is LogLevel.DEBUG
    monkeypatch.setenv("CONFIGMESH_LOG_LEVEL", "ERROR")
    assert load(env_file).log_level is LogLevel.ERROR


def test_env_example_is_valid() -> None:
    assert load(BACKEND_DIR / ".env.example").database_url is not None
