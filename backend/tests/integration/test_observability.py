"""Logs, request IDs and metrics."""

import json
import logging
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import httpx2
import pytest
from alembic import command
from fastapi.testclient import TestClient
from prometheus_client.parser import text_string_to_metric_families
from sqlalchemy import make_url

from app.core.config import LogFormat, Settings
from app.main import create_app
from tests.integration.conftest import (
    Tenant,
    administrator_headers,
    alembic_config,
    create_tenant,
    recreate_database,
)
from tests.integration.servers import Proxy, listening, running

STATE = "/environments/production/flags/flag"


def read_metrics(url: str) -> dict[str, float]:
    """Return all samples, named like in Prometheus: name{label="value"}."""
    text = httpx2.get(f"{url}/metrics").text
    return {
        sample.name + "".join(f"|{value}" for _, value in sorted(sample.labels.items())): (
            sample.value
        )
        for family in text_string_to_metric_families(text)
        for sample in family.samples
    }


def wait_for(url: str, name: str, value: float) -> None:
    deadline = time.monotonic() + 10
    while (found := read_metrics(url).get(name)) != value:
        assert time.monotonic() < deadline, f"{name} is {found}"
        time.sleep(0.05)


@pytest.fixture(autouse=True)
def quiet_client() -> Iterator[None]:
    """The HTTP client of the tests logs its requests, too."""
    logger = logging.getLogger("httpx2")
    logger.setLevel(logging.WARNING)
    yield
    logger.setLevel(logging.NOTSET)


@dataclass
class System:
    url: str
    tenant: Tenant
    redis: Proxy


@pytest.fixture(scope="module")
def database() -> Settings:
    """Not the shared one, whose outbox other tests leave full."""
    settings = recreate_database("_test_observability")
    command.upgrade(alembic_config(settings), "head")
    return settings


@pytest.fixture
def system(database: Settings) -> Iterator[System]:
    redis_url = make_url(str(database.redis_url))
    redis = Proxy(redis_url.host or "", redis_url.port or 6379)
    settings = database.model_copy(
        update={
            "redis_url": f"redis://127.0.0.1:{redis.port}/0",
            "outbox_poll_seconds": 0.05,
            "report_seconds": 0.1,
            "heartbeat_seconds": 0.2,
            "log_format": LogFormat.JSON,
        }
    )
    with (
        running(settings) as url,
        httpx2.Client(base_url=url, headers=administrator_headers(database), timeout=10) as client,
    ):
        tenant = create_tenant(client)
        tenant.add_environment("production")
        tenant.add_flag("flag")
        # The events of the steps above, before a test counts others.
        wait_for(url, "configmesh_events_published_total", 2)
        yield System(url, tenant, redis)


def log_lines(capsys: pytest.CaptureFixture[str]) -> list[dict[str, Any]]:
    return [json.loads(line) for line in capsys.readouterr().err.splitlines() if line[:1] == "{"]


@pytest.mark.parametrize("given", ["my-request_1", None, "", "a b", "x" * 65, "ü"])
def test_every_answer_has_a_request_id(client: TestClient, given: str | None) -> None:
    headers = {} if given is None else {"X-Request-ID": given.encode()}
    for path, status in (("/health", 200), ("/unknown", 404), ("/api/v1/users", 200)):
        response = client.get(path, headers=headers)  # type: ignore[arg-type]
        assert response.status_code == status
        answered = response.headers["X-Request-ID"]
        if given == "my-request_1":
            assert answered == given
        else:
            assert len(answered) == 32


def test_unexpected_error_has_a_request_id_and_no_details(database: Settings) -> None:
    app = create_app(database)

    @app.get("/broken")
    def broken() -> None:
        raise RuntimeError("internal secret")

    client = TestClient(app, raise_server_exceptions=False)
    response = client.get("/broken", headers={"X-Request-ID": "abc"})
    assert (response.status_code, response.json()) == (500, {"detail": "Internal error"})
    assert response.headers["X-Request-ID"] == "abc"
    metrics = client.get("/metrics").text
    line = 'configmesh_http_requests_total{method="GET",route="/broken",status="500"} 1.0'
    assert line in metrics


def test_a_change_can_be_followed_through_the_log(
    system: System, capsys: pytest.CaptureFixture[str]
) -> None:
    path = f"/api/v1/organizations/{system.tenant.id}{STATE}"
    with listening(system.url, system.tenant) as stream:
        before = stream.next()
        capsys.readouterr()
        body = {"enabled": True, "expected_revision": 1}
        headers = {"X-Request-ID": "change-1"}
        assert system.tenant.client.patch(path, json=body, headers=headers).status_code == 200
        version = stream.next()
    assert version == before + 1

    messages: dict[str, dict[str, Any]] = {}
    deadline = time.monotonic() + 5
    # "Sent event" is written after the transaction, when the SDK may already know.
    while len(messages) < 3 and time.monotonic() < deadline:
        for line in log_lines(capsys):
            if line.get("request_id") == "change-1":
                messages[line["message"]] = line
        time.sleep(0.02)
    assert messages.keys() == {"Request", "Sent event", "Received event"}
    assert messages["Request"]["status"] == 200
    assert messages["Request"]["path"] == path
    assert messages["Received event"]["version"] == version


def test_log_contains_no_secrets(system: System, capsys: pytest.CaptureFixture[str]) -> None:
    client = system.tenant.client
    key = system.tenant.sdk_headers()["Authorization"].removeprefix("Bearer ")
    client.get("/api/v1/sdk/configuration", headers={"Authorization": f"Bearer {key}"})
    client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "pass-word-1"})
    client.get("/api/v1/users", params={"token": "in-the-query"})
    client.get("/a%0Ab")
    log = capsys.readouterr().err
    assert "/a%0Ab" in log
    session = client.headers["Authorization"].removeprefix("Bearer ")
    for secret in (key, session, "pass-word-1", "in-the-query"):
        assert secret not in log


def test_metrics_count_requests_by_pattern_without_naming_customers(system: System) -> None:
    system.tenant.get("/flags/flag")
    system.tenant.get("/flags/missing", 404)
    httpx2.request("TRACE", f"{system.url}/nowhere")
    metrics = read_metrics(system.url)
    route = "/organizations/{organization_id}/flags/{flag_key}"
    assert metrics[f"configmesh_http_requests_total|GET|{route}|200"] == 1
    assert metrics[f"configmesh_http_requests_total|GET|{route}|404"] == 1
    assert metrics["configmesh_http_requests_total|OTHER|unknown|404"] == 1
    assert metrics["process_resident_memory_bytes"] > 0
    assert system.tenant.id not in httpx2.get(f"{system.url}/metrics").text


def test_metrics_show_connected_sdks(system: System) -> None:
    with listening(system.url, system.tenant) as stream:
        stream.next()
        metrics = read_metrics(system.url)
        assert metrics["configmesh_sdk_connections"] == 1
        assert metrics["configmesh_sdk_connections_opened_total"] == 1
    wait_for(system.url, "configmesh_sdk_connections", 0)


def test_metrics_reveal_events_that_cannot_be_sent(system: System) -> None:
    before = read_metrics(system.url)
    system.redis.cut()
    system.tenant.edit(STATE, {"rollout_percentage": 7})
    wait_for(system.url, "configmesh_outbox_pending_events", 1)
    during = read_metrics(system.url)
    assert during["configmesh_background_failures_total|publish"] > 0
    time.sleep(0.3)
    assert read_metrics(system.url)["configmesh_outbox_oldest_event_seconds"] > 0.2

    system.redis.restore()
    wait_for(system.url, "configmesh_outbox_pending_events", 0)
    after = read_metrics(system.url)
    sent = "configmesh_events_published_total"
    assert after[sent] == before[sent] + 1
    assert after["configmesh_outbox_oldest_event_seconds"] == 0
    assert after["configmesh_event_delay_seconds_count"] >= 1
