"""Two backend instances as real servers, connected only through PostgreSQL and Redis."""

import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4, uuid7

import httpx2
import pytest
from alembic import command
from fastapi.testclient import TestClient
from redis import Redis

from app.core.config import Settings
from app.main import create_app
from app.modules.distribution import connections
from app.modules.distribution.connections import (
    Connection,
    load_connections,
    save_connections,
)
from app.modules.distribution.outbox import CHANNEL
from tests.integration.conftest import (
    Tenant,
    administrator_headers,
    alembic_config,
    create_tenant,
    recreate_database,
)
from tests.integration.servers import listening, running

UNREACHABLE = "redis://127.0.0.1:1"


@pytest.fixture(scope="module")
def shared() -> Settings:
    """A separate database, because these servers empty the outbox."""
    settings = recreate_database("_test_distribution")
    command.upgrade(alembic_config(settings), "head")
    return settings.model_copy(
        update={
            "outbox_poll_seconds": 0.05,
            # Practically never, so that only events can deliver a change.
            "reconcile_seconds": 3600,
            "heartbeat_seconds": 0.2,
            "report_seconds": 0.1,
        }
    )


@pytest.fixture(scope="module")
def first(shared: Settings) -> Iterator[str]:
    with running(shared) as url:
        yield url


@pytest.fixture(scope="module")
def second(shared: Settings) -> Iterator[str]:
    with running(shared) as url:
        yield url


@pytest.fixture
def tenant(shared: Settings, first: str) -> Iterator[Tenant]:
    """An organization that is changed only through the first instance."""
    with httpx2.Client(base_url=first, headers=administrator_headers(shared)) as client:
        tenant = create_tenant(client)
        tenant.add_environment("production")
        tenant.add_flag("flag")
        yield tenant


def set_percentage(tenant: Tenant, percentage: int) -> None:
    tenant.edit(
        "/environments/production/flags/flag", {"enabled": True, "rollout_percentage": percentage}
    )


def send(settings: Settings, **fields: Any) -> None:
    event = {
        "event_id": str(uuid7()),
        "event_type": "CONFIGURATION_UPDATED",
        "organization_id": str(uuid4()),
        "environment": "production",
        "flag_key": None,
        "timestamp": "2026-12-30T10:00:00Z",
        **fields,
    }
    with Redis.from_url(str(settings.redis_url)) as redis:
        redis.publish(CHANNEL, json.dumps(event))


def test_change_reaches_clients_of_every_instance(first: str, second: str, tenant: Tenant) -> None:
    with listening(first, tenant) as near, listening(second, tenant) as far:
        assert (near.next(), far.next()) == (2, 2), "the current version comes first"
        for version in (3, 4, 5):
            set_percentage(tenant, version)
            assert (near.next(), far.next()) == (version, version)


def test_other_environments_are_not_told(second: str, tenant: Tenant) -> None:
    tenant.add_environment("staging")
    with listening(second, tenant, "staging") as staging:
        assert staging.next() == 1
        set_percentage(tenant, 10)
        staging.expect_nothing()


def test_duplicate_old_and_unreadable_events_are_ignored(
    shared: Settings, second: str, tenant: Tenant
) -> None:
    environment_id = tenant.get("/environments/production")["id"]
    with listening(second, tenant) as stream:
        assert stream.next() == 2
        send(shared, environment_id=environment_id, version=2)
        send(shared, environment_id=environment_id, version=1)
        send(shared, environment_id=environment_id, version="unreadable")
        send(shared, environment_id=str(uuid4()), version=99)
        stream.expect_nothing()

        set_percentage(tenant, 10)
        assert stream.next() == 3, "still working after an unreadable event"


def test_change_during_a_redis_disconnection_is_found(
    shared: Settings, second: str, tenant: Tenant
) -> None:
    """The periodic check is off here, so only the check after reconnecting can help."""
    with listening(second, tenant) as stream, Redis.from_url(str(shared.redis_url)) as redis:
        assert stream.next() == 2
        for version in range(3, 8):
            assert redis.client_kill_filter(_type="pubsub") >= 1
            set_percentage(tenant, version)
            assert stream.next() == version


def test_changes_are_saved_and_found_without_redis(shared: Settings) -> None:
    settings = shared.model_copy(update={"redis_url": UNREACHABLE, "reconcile_seconds": 0.2})
    with (
        running(settings) as url,
        httpx2.Client(base_url=url, headers=administrator_headers(shared)) as client,
    ):
        tenant = create_tenant(client)
        tenant.add_environment("production")
        tenant.add_flag("flag")
        with listening(url, tenant) as stream:
            assert stream.next() == 2
            set_percentage(tenant, 10)
            assert stream.next() == 3


def test_open_streams_receive_heartbeats(second: str, tenant: Tenant) -> None:
    with listening(second, tenant) as stream:
        assert stream.next() == 2
        stream.heartbeats.get(timeout=5)
        stream.heartbeats.get(timeout=5)


def test_open_streams_hold_no_database_connection(shared: Settings) -> None:
    """The pool allows 15 connections, so 20 streams would block everything else."""
    with (
        running(shared) as url,
        httpx2.Client(base_url=url, headers=administrator_headers(shared)) as client,
    ):
        tenant = create_tenant(client)
        tenant.add_environment("production")
        streams = [listening(url, tenant) for _ in range(20)]
        opened = [stream.__enter__() for stream in streams]
        assert [stream.next() for stream in opened] == [1] * 20
        tenant.add_flag("flag")
        assert [stream.next() for stream in opened] == [2] * 20
        for stream in streams:
            stream.__exit__(None, None, None)


def test_revoked_key_ends_open_streams(shared: Settings) -> None:
    settings = shared.model_copy(update={"reconcile_seconds": 0.2})
    headers = administrator_headers(shared)
    with running(settings) as url, httpx2.Client(base_url=url, headers=headers) as client:
        tenant = create_tenant(client)
        tenant.add_environment("production")
        other = Tenant(client, tenant.id)
        with listening(url, tenant) as revoked, listening(url, other) as valid:
            assert (revoked.next(), valid.next()) == (1, 1)
            prefix = tenant.api_keys["production"].rpartition("_")[0]
            keys = tenant.get("/environments/production/api-keys")["items"]
            key_id = next(key["id"] for key in keys if key["key_prefix"] == prefix)
            tenant.delete(f"/environments/production/api-keys/{key_id}")
            assert revoked.ended.wait(5)
            tenant.add_flag("flag")
            assert valid.next() == 2, "other keys keep working"


def test_connections_of_all_instances_are_listed(
    shared: Settings, first: str, second: str, tenant: Tenant
) -> None:
    path = "/environments/production/sdk-connections"

    def wait_for(count: int) -> Any:
        deadline = time.monotonic() + 10
        while len((result := tenant.get(path))["items"]) != count:
            assert time.monotonic() < deadline, result
            time.sleep(0.05)
        return result

    assert tenant.get(path) == {"latest_version": 2, "items": []}
    with listening(first, tenant) as near:
        near.next()
        with listening(second, tenant) as far:
            far.next()
            wait_for(2)
            set_percentage(tenant, 10)
            assert (near.next(), far.next()) == (3, 3)
            deadline = time.monotonic() + 10
            while {item["announced_version"] for item in wait_for(2)["items"]} != {3}:
                assert time.monotonic() < deadline
                time.sleep(0.05)
        result = wait_for(1)
        assert result["latest_version"] == 3
        assert result["items"][0]["api_key_name"] == "Test"
    wait_for(0)


def test_connections_of_a_stopped_instance_disappear(shared: Settings) -> None:
    environment_id = uuid4()
    connection = Connection(
        environment_id=environment_id,
        id=uuid4(),
        api_key_id=uuid4(),
        connected_at=datetime.now(UTC),
        version=1,
    )
    with Redis.from_url(str(shared.redis_url)) as redis, pytest.MonkeyPatch.context() as patch:
        save_connections(redis, [connection], [])
        assert load_connections(redis, environment_id) == [connection]
        patch.setattr(connections, "MAX_AGE", timedelta(0))
        assert load_connections(redis, environment_id) == []
        patch.undo()
        assert load_connections(redis, environment_id) == [], "it was removed"


def test_connections_are_unavailable_without_redis(shared: Settings, tenant: Tenant) -> None:
    settings = shared.model_copy(update={"redis_url": UNREACHABLE})
    client = TestClient(create_app(settings), headers=administrator_headers(shared))
    Tenant(client, tenant.id).get("/environments/production/sdk-connections", 503)


def test_unchanged_configuration_is_not_sent_again(client: TestClient) -> None:
    tenant = create_tenant(client)
    tenant.add_environment("production")
    path, key = "/api/v1/sdk/configuration", tenant.sdk_headers()
    first = client.get(path, headers=key)
    assert first.json() == {"version": 1, "snapshot": {"schema_version": 2, "flags": {}}}
    tag = first.headers["etag"]
    assert (tag, first.headers["cache-control"]) == ('"1"', "no-store")

    for header in (tag, f"W/{tag}", f'"7", {tag}'):
        response = client.get(path, headers={**key, "If-None-Match": header})
        assert (response.status_code, response.content) == (304, b""), header

    tenant.add_flag("flag")
    response = client.get(path, headers={**key, "If-None-Match": tag})
    assert (response.status_code, response.json()["version"]) == (200, 2)
