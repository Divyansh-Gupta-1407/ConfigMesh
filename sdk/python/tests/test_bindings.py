"""Checks the bridge between Python and C++. The C++ tests cover the SDK itself."""

import json
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from configmesh import Client, ConfigMeshError

SPEC = json.loads(
    (Path(__file__).parents[3] / "spec/evaluation-cases.json").read_text(encoding="utf-8")
)
VALUES = [True, 7, -7, 2**53 - 1, 0.5, "नमस्ते 🚀", {"a": [1, None, {"b": False}]}]


def snapshot() -> dict[str, Any]:
    flags = dict(SPEC["snapshot"]["flags"])
    for index, value in enumerate(VALUES):
        flags[f"value-{index}"] = {**flags["on"], "value": value}
    return {**SPEC["snapshot"], "flags": flags}


class Handler(BaseHTTPRequestHandler):
    version = 7

    def do_GET(self) -> None:
        body = json.dumps({"version": self.version, "snapshot": snapshot()}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: Any) -> None:
        pass


def make_client(url: str) -> Client:
    return Client(
        base_url=url,
        organization_id="org",
        environment="production",
        timeout_seconds=2,
        automatic_updates=False,
    )


@pytest.fixture(scope="module")
def client() -> Iterator[Client]:
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = make_client(f"http://127.0.0.1:{server.server_port}")
    client.initialize()
    server.shutdown()
    server.server_close()
    yield client


@pytest.mark.parametrize("case", SPEC["cases"], ids=lambda case: case["name"])
def test_matches_shared_cases(client: Client, case: dict[str, Any]) -> None:
    result = client.evaluate(case["flag_key"], case["user_id"], case["attributes"])
    assert {name: getattr(result, name) for name in case["expected"]} == case["expected"]
    assert result.config_version == 7


@pytest.mark.parametrize("index", range(len(VALUES)))
def test_values_keep_their_type(client: Client, index: int) -> None:
    assert repr(client.get_value(f"value-{index}")) == repr(VALUES[index])


def test_fallbacks(client: Client) -> None:
    assert client.is_enabled("on") is True
    assert client.is_enabled("unknown") is False
    assert client.is_enabled("unknown", fallback=True) is True
    assert client.get_value("unknown", fallback={"a": 1}) == {"a": 1}


def test_failed_download_raises_and_client_stays_usable() -> None:
    client = make_client("http://127.0.0.1:1")
    with pytest.raises(ConfigMeshError, match="could not reach"):
        client.initialize()
    assert client.config_version is None
    assert client.evaluate("on").reason == "CLIENT_NOT_READY"
    assert client.is_enabled("on", "user", {"a": 1}, fallback=True) is True


def test_invalid_arguments_raise_python_errors(client: Client) -> None:
    with pytest.raises(ValueError, match="organization_id"):
        Client(base_url="http://localhost", organization_id="", environment="production")
    with pytest.raises(ValueError, match="timeout"):
        Client(base_url="x", organization_id="x", environment="x", timeout_seconds=0)
    with pytest.raises(ValueError, match="reconcile_interval"):
        Client(base_url="x", organization_id="x", environment="x", reconcile_interval_seconds=-1)
    with pytest.raises(TypeError, match="unsupported type"):
        client.is_enabled("on", "user", {"a": object()})
    with pytest.raises(TypeError, match="keys"):
        client.is_enabled("on", "user", {"a": {1: 2}})
    endless: list[Any] = []
    endless.append(endless)
    with pytest.raises(RecursionError):
        client.is_enabled("on", "user", {"a": endless})


def test_download_does_not_block_other_threads() -> None:
    """The server runs in this process, so it can only answer if the lock is released."""
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    make_client(f"http://127.0.0.1:{server.server_port}").initialize()
    server.shutdown()
    server.server_close()


def test_updates_arrive_in_the_background() -> None:
    """The stand-in has no event stream, so this uses the regular check."""
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = Client(
        base_url=f"http://127.0.0.1:{server.server_port}",
        organization_id="org",
        environment="production",
        reconcile_interval_seconds=0.05,
    )
    client.initialize()
    assert client.receives_updates is False
    Handler.version = 8
    try:
        deadline = time.monotonic() + 5
        while client.config_version != 8 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert client.config_version == 8
    finally:
        Handler.version = 7
        del client  # Stops the background thread before the server.
        server.shutdown()
        server.server_close()


def test_configuration_is_saved_for_the_next_start(tmp_path: Path) -> None:
    def client(port: int) -> Client:
        return Client(
            base_url=f"http://127.0.0.1:{port}",
            organization_id="org",
            environment="production",
            automatic_updates=False,
            cache_directory=str(tmp_path),
        )

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client(server.server_port).initialize()
    server.shutdown()
    server.server_close()

    offline = client(1)
    with pytest.raises(ConfigMeshError):
        offline.initialize()
    assert offline.config_version == 7
