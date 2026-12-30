"""Fixtures for tests that use a real PostgreSQL server.

Tests run in a separate database named after the configured one plus "_test",
which is recreated for every run. The development database is never touched.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import httpx2
import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, make_url, text
from sqlalchemy.orm import Session

from app.core.config import BACKEND_DIR, Settings, get_settings
from app.core.secrets import hash_token, new_token
from app.main import create_app
from app.modules.identity.models import Membership, Role, User, UserSession


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if Path(__file__).parent in item.path.parents:
            item.add_marker(pytest.mark.integration)


def recreate_database(suffix: str) -> Settings:
    """Create an empty database next to the configured one."""
    url = make_url(str(get_settings().database_url))
    name = f"{url.database}{suffix}"
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    quoted = admin.dialect.identifier_preparer.quote(name)
    with admin.connect() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS {quoted} WITH (FORCE)"))
        connection.execute(text(f"CREATE DATABASE {quoted}"))
    admin.dispose()
    test_url = url.set(database=name).render_as_string(hide_password=False)
    return Settings.model_validate(
        {
            "database_url": test_url,
            "redis_url": str(get_settings().redis_url),
            "encryption_keys": Fernet.generate_key().decode(),
        }
    )


def alembic_config(settings: Settings) -> Config:
    config = Config(BACKEND_DIR / "alembic.ini")
    config.attributes["settings"] = settings
    return config


@pytest.fixture(scope="session")
def settings() -> Settings:
    settings = recreate_database("_test")
    command.upgrade(alembic_config(settings), "head")
    return settings


@pytest.fixture(scope="session")
def engine(settings: Settings) -> Iterator[Engine]:
    """Direct database access, bypassing the application."""
    engine = create_engine(str(settings.database_url))
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def client(settings: Settings) -> TestClient:
    # Without "with TestClient(...)", the background work does not start. Tests can
    # then examine the outbox without something else emptying it.
    return TestClient(create_app(settings), headers=administrator_headers(settings))


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def add_user(
    settings: Settings,
    *,
    platform_administrator: bool = False,
    membership: tuple[str, Role] | None = None,
) -> tuple[User, dict[str, str]]:
    """Create a logged-in user directly in the database, without the slow password hash.

    Returns the user and the headers for their requests.
    """
    token = new_token("cms")
    engine = create_engine(str(settings.database_url))
    with Session(engine, expire_on_commit=False) as session, session.begin():
        user = User(
            email=f"{uuid7().hex}@example.com",
            display_name="Test",
            platform_administrator=platform_administrator,
        )
        session.add(user)
        session.flush()
        expires_at = datetime.now(UTC) + timedelta(hours=1)
        session.add(
            UserSession(user_id=user.id, token_hash=hash_token(token), expires_at=expires_at)
        )
        if membership is not None:
            organization_id, role = membership
            session.add(
                Membership(organization_id=UUID(organization_id), user_id=user.id, role=role)
            )
    engine.dispose()
    return user, bearer(token)


def administrator_headers(settings: Settings) -> dict[str, str]:
    return add_user(settings, platform_administrator=True)[1]


@dataclass
class Tenant:
    """An organization of its own for each test, so tests cannot affect each other."""

    client: httpx2.Client
    id: str
    # Instead of the client's own, which belong to a platform administrator.
    headers: dict[str, str] | None = None
    api_keys: dict[str, str] = field(default_factory=dict)

    def acting_as(self, headers: dict[str, str]) -> Tenant:
        return Tenant(self.client, self.id, headers)

    def request(self, method: str, path: str, status: int, json: Any = None) -> Any:
        url = f"/api/v1/organizations/{self.id}{path}"
        response = self.client.request(method, url, json=json, headers=self.headers)
        assert response.status_code == status, response.text
        return response.json() if response.content else None

    def get(self, path: str, status: int = 200) -> Any:
        return self.request("GET", path, status)

    def post(self, path: str, json: Any, status: int = 201) -> Any:
        return self.request("POST", path, status, json)

    def patch(self, path: str, json: Any, status: int = 200) -> Any:
        return self.request("PATCH", path, status, json)

    def edit(self, path: str, json: Any, status: int = 200) -> Any:
        """Change a flag or its state, based on its latest revision."""
        url = f"/api/v1/organizations/{self.id}{path}"
        current = self.client.get(url, headers=self.headers).json()
        return self.patch(path, {"expected_revision": current.get("revision", 1), **json}, status)

    def delete(self, path: str, status: int = 204) -> Any:
        return self.request("DELETE", path, status)

    def add_environment(self, key: str) -> Any:
        return self.post("/environments", {"key": key, "name": key.title()})

    def add_flag(self, key: str, **fields: Any) -> Any:
        return self.post("/flags", {"key": key, "name": key, **fields})

    def sdk_headers(self, environment: str = "production") -> dict[str, str]:
        """Return the headers of an SDK with a key for this environment."""
        if environment not in self.api_keys:
            path = f"/environments/{environment}/api-keys"
            self.api_keys[environment] = self.post(path, {"name": "Test"})["key"]
        return bearer(self.api_keys[environment])

    def configuration(self, environment: str) -> Any:
        return self.get(f"/environments/{environment}/configuration")


def create_tenant(client: httpx2.Client) -> Tenant:
    response = client.post(
        "/api/v1/organizations", json={"key": f"org-{uuid7().hex}", "name": "Test"}
    )
    assert response.status_code == 201, response.text
    return Tenant(client, response.json()["id"])


@pytest.fixture
def tenant(client: TestClient) -> Tenant:
    return create_tenant(client)


@pytest.fixture
def other_tenant(client: TestClient) -> Tenant:
    return create_tenant(client)
