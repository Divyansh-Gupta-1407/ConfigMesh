"""Starts the demo services as separate processes, for the demonstration and the tests."""

import os
import subprocess
import sys
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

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
