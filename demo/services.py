"""Starts the demo services as separate processes, and can cut their connection to ConfigMesh."""

import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, suppress
from pathlib import Path
from urllib.parse import urlsplit

import httpx2

DEMO_DIR = Path(__file__).resolve().parent


@contextmanager
def running(name: str, port: int, environment: Mapping[str, str] | None = None) -> Iterator[str]:
    """Run one service until the block ends, and return its URL once it answers."""
    url = f"http://127.0.0.1:{port}"
    process = subprocess.Popen(
        [
            *(sys.executable, "-m", "uvicorn", f"{name}.main:app"),
            *("--port", str(port), "--log-level", "warning"),
        ],
        cwd=DEMO_DIR,
        env={**os.environ, **(environment or {})},
    )
    try:
        _wait_until_ready(name, url, process)
        yield url
    finally:
        process.terminate()
        process.wait(timeout=10)


def _wait_until_ready(name: str, url: str, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"{name} stopped while starting. Is its port already in use?")
        try:
            if httpx2.get(f"{url}/health", timeout=1).is_success:
                return
        except httpx2.HTTPError:
            time.sleep(0.1)
    raise RuntimeError(f"{name} did not start in time")


class Link:
    """A connection to ConfigMesh that can be interrupted, to simulate an outage.

    Applications use `url` instead of the real address. Everything is passed on
    unchanged until cut() is called.
    """

    def __init__(self, url: str) -> None:
        address = urlsplit(url)
        if address.scheme != "http" or address.hostname is None:
            raise ValueError("Only http:// addresses are supported")
        self._target = (address.hostname, address.port or 80)
        self._lock = threading.Lock()
        self._working = True
        self._open: set[socket.socket] = set()
        self._listener = socket.create_server(("127.0.0.1", 0), backlog=1024)
        self.url = f"http://127.0.0.1:{self._listener.getsockname()[1]}"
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
                try:
                    if not self._working:
                        raise ConnectionRefusedError
                    server = socket.create_connection(self._target, timeout=5)
                except OSError:
                    client.close()
                    continue
                server.settimeout(None)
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
