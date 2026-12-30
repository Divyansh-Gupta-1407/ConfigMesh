"""Real servers, connected SDK stand-ins, and connections that can be cut."""

import json
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from queue import Empty, Queue

import httpx2
import pytest
import uvicorn

from app.core.config import Settings
from app.main import create_app
from tests.integration.conftest import Tenant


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


class Stream:
    def __init__(self) -> None:
        self.versions: Queue[int] = Queue()
        self.heartbeats: Queue[None] = Queue()
        self.ended = threading.Event()

    def next(self, timeout: float = 5) -> int:
        return self.versions.get(timeout=timeout)

    def expect_nothing(self) -> None:
        with pytest.raises(Empty):
            self.versions.get(timeout=0.5)


@contextmanager
def listening(url: str, tenant: Tenant, environment: str = "production") -> Iterator[Stream]:
    stream = Stream()
    path = f"{url}/api/v1/sdk/events"
    headers = tenant.sdk_headers(environment)
    ready = threading.Event()
    stop = threading.Event()

    def read() -> None:
        # The server ends open streams when it shuts down.
        with (
            suppress(httpx2.RemoteProtocolError),
            httpx2.stream("GET", path, headers=headers, timeout=10) as response,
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
        stream.ended.set()

    thread = threading.Thread(target=read, daemon=True)
    thread.start()
    assert ready.wait(5)
    try:
        yield stream
    finally:
        stop.set()  # Takes effect at the next heartbeat.


class Proxy:
    """Passes connections on to a real service until it is told to fail."""

    def __init__(self, host: str, port: int) -> None:
        self._target = (host, port)
        self._working = True
        self._lock = threading.Lock()
        self._open: set[socket.socket] = set()
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.port: int = self._listener.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def cut(self) -> None:
        """Break all connections and refuse new ones."""
        with self._lock:
            self._working = False
            for connection in self._open:
                with suppress(OSError):
                    connection.shutdown(socket.SHUT_RDWR)

    def restore(self) -> None:
        with self._lock:
            self._working = True

    def _accept(self) -> None:
        while True:
            client, _ = self._listener.accept()
            with self._lock:
                if not self._working:
                    client.close()
                    continue
                server = socket.create_connection(self._target)
                self._open |= {client, server}
            for source, target in ((client, server), (server, client)):
                threading.Thread(target=self._copy, args=(source, target), daemon=True).start()

    def _copy(self, source: socket.socket, target: socket.socket) -> None:
        with suppress(OSError):
            while data := source.recv(65536):
                target.sendall(data)
        with suppress(OSError):
            target.shutdown(socket.SHUT_RDWR)
        with self._lock:
            self._open.discard(source)
