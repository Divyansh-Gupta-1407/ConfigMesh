"""Runs the three services as real processes.

Only the ConfigMesh backend is simulated, so that the tests can count its requests and
switch it off.
"""

import json
import socket
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx2
import pytest

from services import running

BETA = {
    "key": "beta-testers",
    "condition": {"attribute": "groups", "operator": "contains", "value": "beta"},
    "rollout_percentage": 100,
}


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


class ConfigMesh:
    """A stand-in for the backend's configuration endpoint."""

    def __init__(self) -> None:
        self.version = 0
        self.paths: list[str] = []
        self.body = b""
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                outer.paths.append(self.path)
                self.send_response(200)
                self.send_header("Content-Length", str(len(outer.body)))
                self.end_headers()
                self.wfile.write(outer.body)

            def log_message(self, *args: Any) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def publish(self, percentage: int, rules: list[Any] | None = None) -> None:
        self.version += 1
        flag = {
            "value_type": "boolean",
            "enabled": True,
            "value": True,
            "default_value": False,
            "rollout_percentage": percentage,
            "rules": rules or [],
        }
        snapshot = {"schema_version": 2, "flags": {"new_payment_gateway": flag}}
        self.body = json.dumps({"version": self.version, "snapshot": snapshot}).encode()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture
def configmesh() -> Iterator[ConfigMesh]:
    configmesh = ConfigMesh()
    yield configmesh
    configmesh.stop()


@pytest.fixture(scope="module")
def user_url() -> Iterator[str]:
    with running("user_service", free_port()) as url:
        yield url


@pytest.fixture(scope="module")
def payment_url() -> Iterator[str]:
    with running("payment_service", free_port()) as url:
        yield url


@pytest.fixture
def environment(configmesh: ConfigMesh, user_url: str, payment_url: str) -> dict[str, str]:
    return {
        "ORDER_SERVICE_CONFIGMESH_URL": configmesh.url,
        "ORDER_SERVICE_CONFIGMESH_ORGANIZATION_ID": "org",
        "ORDER_SERVICE_USER_SERVICE_URL": user_url,
        "ORDER_SERVICE_PAYMENT_SERVICE_URL": payment_url,
    }


def order(url: str, user_id: str = "user_1") -> Any:
    response = httpx2.post(f"{url}/orders", json={"user_id": user_id, "amount_cents": 500})
    assert response.status_code == 201, response.text
    return response.json()


def test_flag_decides_the_gateway(configmesh: ConfigMesh, environment: dict[str, str]) -> None:
    configmesh.publish(0, [BETA])
    with running("order_service", free_port(), environment) as url:
        regular = order(url, "user_1")
        beta = order(url, "user_10")
        assert (regular["gateway"], beta["gateway"]) == ("legacy", "new")
        assert beta["payment_id"].startswith("new-")
        assert beta["decision"]["reason"] == "TARGETING_RULE"

        configmesh.publish(100)
        assert order(url)["gateway"] == "legacy", "changes are not loaded until a refresh"
        refreshed = httpx2.post(f"{url}/configuration/refresh").json()
        assert refreshed == {"config_version": 2}
        assert order(url)["gateway"] == "new"


def test_orders_need_no_request_and_survive_an_outage(
    configmesh: ConfigMesh, environment: dict[str, str]
) -> None:
    configmesh.publish(100)
    with running("order_service", free_port(), environment) as url:
        for number in range(1, 21):
            assert order(url, f"user_{number}")["gateway"] == "new"
        assert configmesh.paths == [
            "/api/v1/organizations/org/environments/production/configuration"
        ]

        configmesh.stop()
        assert order(url)["gateway"] == "new"
        assert httpx2.post(f"{url}/configuration/refresh").status_code == 503
        assert order(url)["gateway"] == "new"


def test_starts_on_the_legacy_gateway_without_configmesh(environment: dict[str, str]) -> None:
    environment["ORDER_SERVICE_CONFIGMESH_URL"] = "http://127.0.0.1:1"
    with running("order_service", free_port(), environment) as url:
        result = order(url)
        assert result["gateway"] == "legacy"
        assert result["decision"]["reason"] == "CLIENT_NOT_READY"


def test_errors_from_other_services(configmesh: ConfigMesh, environment: dict[str, str]) -> None:
    configmesh.publish(100)
    environment["ORDER_SERVICE_PAYMENT_SERVICE_URL"] = "http://127.0.0.1:1"
    with running("order_service", free_port(), environment) as url:

        def status(user_id: str) -> int:
            body = {"user_id": user_id, "amount_cents": 500}
            return httpx2.post(f"{url}/orders", json=body).status_code

        assert status("unknown") == 404
        assert status("../health") == 422
        assert status("user_1") == 502
