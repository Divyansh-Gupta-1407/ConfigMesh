"""Failures of PostgreSQL and Redis while a backend is running."""

import socket
import time
from collections.abc import Iterator
from dataclasses import dataclass

import httpx2
import pytest
from alembic import command
from sqlalchemy import create_engine, make_url, text

from app.core.config import Settings
from tests.integration.conftest import (
    Tenant,
    administrator_headers,
    alembic_config,
    bearer,
    create_tenant,
    recreate_database,
)
from tests.integration.servers import Proxy, listening, running

STATE = "/environments/production/flags/flag"


@dataclass
class System:
    settings: Settings
    postgres: Proxy
    redis: Proxy
    tenant: Tenant
    url: str


@pytest.fixture(scope="module")
def direct() -> Settings:
    settings = recreate_database("_test_outages")
    command.upgrade(alembic_config(settings), "head")
    return settings.model_copy(
        update={
            "outbox_poll_seconds": 0.05,
            # Practically never, so that each test shows which mechanism recovers.
            "reconcile_seconds": 3600,
            "heartbeat_seconds": 0.2,
        }
    )


@pytest.fixture
def system(direct: Settings) -> Iterator[System]:
    postgres_url = make_url(str(direct.database_url))
    redis_url = make_url(str(direct.redis_url))
    postgres = Proxy(postgres_url.host or "", postgres_url.port or 5432)
    redis = Proxy(redis_url.host or "", redis_url.port or 6379)
    settings = direct.model_copy(
        update={
            "database_url": postgres_url.set(host="127.0.0.1", port=postgres.port).render_as_string(
                hide_password=False
            ),
            "redis_url": redis_url.set(host="127.0.0.1", port=redis.port).render_as_string(
                hide_password=False
            ),
        }
    )
    headers = administrator_headers(direct)
    with (
        running(settings) as url,
        httpx2.Client(base_url=url, timeout=20, headers=headers) as client,
    ):
        tenant = create_tenant(client)
        tenant.add_environment("production")
        tenant.add_flag("flag")
        yield System(settings, postgres, redis, tenant, url)


def test_postgres_outage(system: System) -> None:
    tenant = system.tenant
    change = {"enabled": True, "expected_revision": 1}
    with listening(system.url, tenant) as stream:
        assert stream.next() == 2
        system.postgres.cut()
        for _ in range(3):
            tenant.patch(STATE, change, 503)
            tenant.get("/environments/production/configuration", 503)
            sdk = tenant.sdk_headers()
            assert tenant.client.get("/api/v1/sdk/events", headers=sdk).status_code == 503
        assert tenant.client.get("/health").status_code == 200
        while not stream.heartbeats.empty():
            stream.heartbeats.get()
        stream.heartbeats.get(timeout=2)  # Connected SDKs stay connected.

        system.postgres.restore()
        assert tenant.configuration("production")["version"] == 2, "nothing was half saved"
        tenant.patch(STATE, change)
        assert stream.next(timeout=15) == 3


def test_redis_outage(system: System) -> None:
    tenant = system.tenant
    with listening(system.url, tenant) as stream:
        assert stream.next() == 2
        system.redis.cut()
        for percentage in (10, 20, 30):
            tenant.edit(STATE, {"enabled": True, "rollout_percentage": percentage})
        assert tenant.configuration("production")["version"] == 5
        stream.expect_nothing()

        system.redis.restore()
        latest = 0
        while latest < 5:
            latest = stream.next(timeout=15)
    wait_until_published(system.settings)


def test_simultaneous_outage(system: System) -> None:
    with listening(system.url, system.tenant) as stream:
        assert stream.next() == 2
        system.postgres.cut()
        system.redis.cut()
        system.tenant.get("/flags", 503)
        system.redis.restore()
        system.postgres.restore()
        system.tenant.edit(STATE, {"enabled": True})
        assert stream.next(timeout=15) == 3


def test_events_survive_a_restart(system: System, direct: Settings) -> None:
    """Changes made without Redis are announced by whichever instance runs next."""
    system.redis.cut()
    system.tenant.edit(STATE, {"enabled": True})
    with running(direct):
        wait_until_published(direct)


def test_unresponsive_postgres_does_not_block_requests_forever(direct: Settings) -> None:
    with socket.create_server(("127.0.0.1", 0)) as silent:  # Connects, but never answers.
        silent_url = make_url(str(direct.database_url)).set(
            host="127.0.0.1", port=silent.getsockname()[1]
        )
        settings = direct.model_copy(
            update={"database_url": silent_url.render_as_string(hide_password=False)}
        )
        with running(settings) as url:
            start = time.monotonic()
            response = httpx2.get(f"{url}/api/v1/organizations", headers=bearer("any"), timeout=30)
            assert response.status_code == 503
            assert time.monotonic() - start < 10


def wait_until_published(settings: Settings) -> None:
    engine = create_engine(str(settings.database_url))
    deadline = time.monotonic() + 15
    pending = text("SELECT count(*) FROM outbox_events WHERE published_at IS NULL")
    while True:
        with engine.connect() as connection:
            if connection.scalar(pending) == 0:
                break
        assert time.monotonic() < deadline, "events are still waiting"
        time.sleep(0.05)
    engine.dispose()
