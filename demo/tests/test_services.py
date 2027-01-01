"""Runs the three services as real processes.

Only the ConfigMesh backend is simulated, so that the tests can count its requests and
switch it off.
"""

import json
import socket
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BufferedIOBase
from pathlib import Path
from typing import Any

import httpx2
import pytest

from services import Link, running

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


class Server(ThreadingHTTPServer):
    daemon_threads = True


class ConfigMesh:
    """A stand-in for the backend's configuration and event endpoints."""

    def __init__(self, port: int = 0) -> None:
        self.version = 0
        self.downloads: list[str] = []
        self.body = b""
        self._changed = threading.Condition()
        self._stopped = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path.endswith("/events"):
                    self.send_response(200)
                    self.end_headers()
                    outer.announce_versions(self.wfile)
                    return
                outer.downloads.append(self.path)
                self.send_response(200)
                self.send_header("Content-Length", str(len(outer.body)))
                self.end_headers()
                self.wfile.write(outer.body)

            def log_message(self, *args: Any) -> None:
                pass

        self._server = Server(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def publish(self, percentage: int, rules: list[Any] | None = None) -> None:
        flag = {
            "value_type": "boolean",
            "enabled": True,
            "value": True,
            "default_value": False,
            "rollout_percentage": percentage,
            "rules": rules or [],
        }
        snapshot = {"schema_version": 2, "flags": {"new_payment_gateway": flag}}
        with self._changed:
            self.version += 1
            self.body = json.dumps({"version": self.version, "snapshot": snapshot}).encode()
            self._changed.notify_all()

    def announce_versions(self, output: BufferedIOBase) -> None:
        sent = 0
        while True:
            with self._changed:
                while not self._stopped and self.version <= sent:
                    self._changed.wait()
                if self._stopped:
                    return
                sent = self.version
            data = json.dumps({"version": sent})
            output.write(f"event: configuration_updated\ndata: {data}\n\n".encode())

    def stop(self) -> None:
        with self._changed:
            self._stopped = True
            self._changed.notify_all()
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
        "ORDER_SERVICE_CONFIGMESH_API_KEY": "cmk_id_secret",
        "ORDER_SERVICE_USER_SERVICE_URL": user_url,
        "ORDER_SERVICE_PAYMENT_SERVICE_URL": payment_url,
    }


def order(url: str, user_id: str = "user_1") -> Any:
    response = httpx2.post(f"{url}/orders", json={"user_id": user_id, "amount_cents": 500})
    assert response.status_code == 201, response.text
    return response.json()


def wait_for(url: str, **expected: Any) -> None:
    """Wait until the Order Service reports this configuration status."""
    deadline = time.monotonic() + 15
    while True:
        status = httpx2.get(f"{url}/configuration").json()
        if status.items() >= expected.items():
            return
        assert time.monotonic() < deadline, status
        time.sleep(0.02)


def test_flag_decides_the_gateway(configmesh: ConfigMesh, environment: dict[str, str]) -> None:
    configmesh.publish(0, [BETA])
    with running("order_service", free_port(), environment) as url:
        regular = order(url, "user_1")
        beta = order(url, "user_10")
        assert (regular["gateway"], beta["gateway"]) == ("legacy", "new")
        assert beta["payment_id"].startswith("new-")
        assert beta["decision"]["reason"] == "TARGETING_RULE"


def test_change_reaches_every_instance(configmesh: ConfigMesh, environment: dict[str, str]) -> None:
    configmesh.publish(0)
    with (
        running("order_service", free_port(), environment) as first,
        running("order_service", free_port(), environment) as second,
    ):
        for percentage, gateway in ((100, "new"), (0, "legacy")):
            configmesh.publish(percentage)
            for url in (first, second):
                wait_for(url, config_version=configmesh.version)
                assert order(url)["gateway"] == gateway


def test_orders_need_no_request_and_survive_an_outage(
    configmesh: ConfigMesh, environment: dict[str, str]
) -> None:
    configmesh.publish(100)
    with running("order_service", free_port(), environment) as url:
        wait_for(url, receives_updates=True)
        for number in range(1, 21):
            assert order(url, f"user_{number}")["gateway"] == "new"
        assert configmesh.downloads == ["/api/v1/sdk/configuration"]

        configmesh.stop()
        wait_for(url, receives_updates=False)
        assert order(url)["gateway"] == "new"


def test_starts_on_the_legacy_gateway_without_configmesh(environment: dict[str, str]) -> None:
    environment["ORDER_SERVICE_CONFIGMESH_URL"] = "http://127.0.0.1:1"
    with running("order_service", free_port(), environment) as url:
        result = order(url)
        assert result["gateway"] == "legacy"
        assert result["decision"]["reason"] == "CLIENT_NOT_READY"


def test_api_key_can_come_from_a_file(
    configmesh: ConfigMesh, environment: dict[str, str], tmp_path: Path
) -> None:
    """This is how it is provided in Docker."""
    configmesh.publish(100)
    key = environment.pop("ORDER_SERVICE_CONFIGMESH_API_KEY")
    (tmp_path / "order_service_configmesh_api_key").write_text(key)
    environment["ORDER_SERVICE_SECRETS_DIRECTORY"] = str(tmp_path)
    with running("order_service", free_port(), environment) as url:
        assert order(url)["gateway"] == "new"


def test_restart_during_an_outage_uses_the_saved_configuration(
    configmesh: ConfigMesh, environment: dict[str, str], tmp_path: Path
) -> None:
    environment["ORDER_SERVICE_CONFIGMESH_CACHE_DIRECTORY"] = str(tmp_path)
    configmesh.publish(100)
    with running("order_service", free_port(), environment) as url:
        assert order(url)["gateway"] == "new"
    configmesh.stop()
    with running("order_service", free_port(), environment) as url:
        result = order(url)
        assert (result["gateway"], result["decision"]["config_version"]) == ("new", 1)


def test_configmesh_may_start_after_the_order_service(environment: dict[str, str]) -> None:
    port = free_port()
    environment["ORDER_SERVICE_CONFIGMESH_URL"] = f"http://127.0.0.1:{port}"
    with running("order_service", free_port(), environment) as url:
        assert order(url)["gateway"] == "legacy"
        configmesh = ConfigMesh(port)
        configmesh.publish(100)
        wait_for(url, config_version=1, receives_updates=True)
        assert order(url)["gateway"] == "new"
        configmesh.stop()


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


def test_failing_gateway_affects_only_its_users(
    configmesh: ConfigMesh, environment: dict[str, str], payment_url: str
) -> None:
    def set_working(working: bool) -> None:
        url = f"{payment_url}/gateways/new"
        httpx2.put(url, json={"working": working}).raise_for_status()

    configmesh.publish(0, [BETA])
    with running("order_service", free_port(), environment) as url:
        set_working(False)
        try:
            body = {"user_id": "user_10", "amount_cents": 500}
            assert httpx2.post(f"{url}/orders", json=body).status_code == 502
            assert order(url, "user_1")["gateway"] == "legacy"
        finally:
            set_working(True)
        assert order(url, "user_10")["gateway"] == "new"


def test_link_can_be_interrupted(configmesh: ConfigMesh, environment: dict[str, str]) -> None:
    """The demonstration simulates its outage like this."""
    configmesh.publish(0)
    link = Link(configmesh.url)
    environment["ORDER_SERVICE_CONFIGMESH_URL"] = link.url
    with running("order_service", free_port(), environment) as url:
        wait_for(url, config_version=1, receives_updates=True)
        link.cut()
        wait_for(url, receives_updates=False)
        configmesh.publish(100)
        assert order(url)["gateway"] == "legacy"
        link.restore()
        wait_for(url, config_version=2, receives_updates=True)
        assert order(url)["gateway"] == "new"
