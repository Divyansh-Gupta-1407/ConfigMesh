"""Two backend instances as real servers, connected only through PostgreSQL and Redis."""

import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from queue import Empty, Queue
from typing import Any
from uuid import uuid4, uuid7

import httpx2
import pytest
import uvicorn
from alembic import command
from fastapi.testclient import TestClient
from redis import Redis

from app.core.config import Settings
from app.main import create_app
from app.modules.distribution.outbox import CHANNEL
from tests.integration.conftest import Tenant, alembic_config, create_tenant, recreate_database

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
        }
    )


@contextmanager
def running(settings: Settings) -> Iterator[str]:
    config = uvicorn.Config(
        create_app(settings), port=0, log_level="error", timeout_graceful_shutdown=1
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started:
            assert time.monotonic() < deadline, "the server did not start"
            time.sleep(0.01)
        yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        assert not thread.is_alive(), "the server did not stop"


@pytest.fixture(scope="module")
def first(shared: Settings) -> Iterator[str]:
    with running(shared) as url:
        yield url


@pytest.fixture(scope="module")
def second(shared: Settings) -> Iterator[str]:
    with running(shared) as url:
        yield url


@pytest.fixture
def tenant(first: str) -> Iterator[Tenant]:
    """An organization that is changed only through the first instance."""
    with httpx2.Client(base_url=first) as client:
        tenant = create_tenant(client)
        tenant.add_environment("production")
        tenant.add_flag("flag")
        yield tenant


class Stream:
    def __init__(self) -> None:
        self.versions: Queue[int] = Queue()
        self.heartbeats: Queue[None] = Queue()

    def next(self, timeout: float = 5) -> int:
        return self.versions.get(timeout=timeout)

    def expect_nothing(self) -> None:
        with pytest.raises(Empty):
            self.versions.get(timeout=0.5)


@contextmanager
def listening(url: str, tenant: Tenant, environment: str = "production") -> Iterator[Stream]:
    stream = Stream()
    path = f"{url}/api/v1/organizations/{tenant.id}/environments/{environment}/events"
    ready = threading.Event()
    stop = threading.Event()

    def read() -> None:
        # The server ends open streams when it shuts down.
        with (
            suppress(httpx2.RemoteProtocolError),
            httpx2.stream("GET", path, timeout=10) as response,
        ):
            assert response.headers["content-type"].startswith("text/event-stream")
            ready.set()
            for line in response.iter_lines():
                if stop.is_set():
                    return
                if line.startswith("data: "):
                    stream.versions.put(json.loads(line.removeprefix("data: "))["version"])
                elif line.startswith(":"):
                    stream.heartbeats.put(None)

    thread = threading.Thread(target=read, daemon=True)
    thread.start()
    assert ready.wait(5)
    try:
        yield stream
    finally:
        stop.set()  # Takes effect at the next heartbeat.


def set_percentage(tenant: Tenant, percentage: int) -> None:
    tenant.patch(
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
    with running(settings) as url, httpx2.Client(base_url=url) as client:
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
    with running(shared) as url, httpx2.Client(base_url=url) as client:
        tenant = create_tenant(client)
        tenant.add_environment("production")
        streams = [listening(url, tenant) for _ in range(20)]
        opened = [stream.__enter__() for stream in streams]
        assert [stream.next() for stream in opened] == [1] * 20
        tenant.add_flag("flag")
        assert [stream.next() for stream in opened] == [2] * 20
        for stream in streams:
            stream.__exit__(None, None, None)


def test_stream_of_unknown_environment_is_not_found(client: TestClient) -> None:
    tenant = create_tenant(client)
    tenant.get("/environments/missing/events", 404)


def test_unchanged_configuration_is_not_sent_again(client: TestClient) -> None:
    tenant = create_tenant(client)
    tenant.add_environment("production")
    path = f"/api/v1/organizations/{tenant.id}/environments/production/configuration"
    tag = client.get(path).headers["etag"]
    assert tag == '"1"'

    for header in (tag, f"W/{tag}", f'"7", {tag}'):
        response = client.get(path, headers={"If-None-Match": header})
        assert (response.status_code, response.content) == (304, b""), header

    tenant.add_flag("flag")
    response = client.get(path, headers={"If-None-Match": tag})
    assert (response.status_code, response.json()["version"]) == (200, 2)
