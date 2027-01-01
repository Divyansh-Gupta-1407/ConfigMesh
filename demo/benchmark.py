"""Measures a running ConfigMesh. See docs/performance.md.

Creates an organization of its own. Load and platform share one computer, so the results
describe that computer, and include the time this program needs.
"""

import argparse
import asyncio
import os
import resource
import statistics
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import httpx2
from configmesh import Client

from run_demo import log_in
from services import Link

FLAGS = 100


def report(name: str, seconds: Sequence[float]) -> None:
    ordered = sorted(seconds)

    def percentile(share: float) -> float:
        return ordered[round(share * (len(ordered) - 1))] * 1000

    print(
        f"{name:<46} n={len(ordered):<5} median {percentile(0.5):8.1f} ms"
        f"   p95 {percentile(0.95):8.1f} ms   max {ordered[-1] * 1000:8.1f} ms",
        flush=True,
    )


def timed(action: Callable[[], Any]) -> float:
    start = time.perf_counter()
    action()
    return time.perf_counter() - start


class Platform:
    """An organization with one environment and some flags."""

    def __init__(self, url: str) -> None:
        self.url = url
        headers = log_in(f"{url}/api/v1")
        self.http = httpx2.Client(base_url=url, headers=headers, timeout=30)
        key = f"benchmark-{uuid4().hex[:8]}"
        organization = self._send("POST", "/api/v1/organizations", {"key": key, "name": key})
        base = f"/api/v1/organizations/{organization['id']}"
        self._send("POST", f"{base}/environments", {"key": "production", "name": "Production"})
        for number in range(FLAGS):
            body = {"key": f"flag_{number}", "name": f"Flag {number}"}
            self._send("POST", f"{base}/flags", body)
        self.environment = f"{base}/environments/production"
        self.key: str = self._send("POST", f"{self.environment}/api-keys", {"name": "B"})["key"]
        self._revision = 1

    def _send(self, method: str, path: str, body: Any = None) -> Any:
        return self.http.request(method, path, json=body).raise_for_status().json()

    def change(self) -> None:
        """Make one change, which creates a new version."""
        percentage = self._revision % 100
        body = {"expected_revision": self._revision, "rollout_percentage": percentage}
        state = self._send("PATCH", f"{self.environment}/flags/flag_0", body)
        self._revision = state["revision"]

    def version(self) -> int:
        version: int = self._send("GET", f"{self.environment}/configuration")["version"]
        return version

    def sdk(self, url: str | None = None) -> Client:
        client = Client(base_url=url or self.url, api_key=self.key)
        client.initialize()
        return client

    def memory_mib(self) -> float:
        for line in self.http.get("/metrics").text.splitlines():
            if line.startswith("process_resident_memory_bytes"):
                return float(line.split()[1]) / 2**20
        raise RuntimeError("The backend does not report its memory")


def wait(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 60
    while not condition():
        if time.monotonic() > deadline:
            raise SystemExit("Waited for too long")
        time.sleep(0.001)


def measure_api(platform: Platform) -> None:
    print("\nAPI response time")
    state = f"{platform.environment}/flags/flag_1"
    sdk_headers = {"Authorization": f"Bearer {platform.key}"}
    unchanged = {**sdk_headers, "If-None-Match": f'"{platform.version()}"'}

    def get(path: str, headers: dict[str, str] | None = None) -> Callable[[], None]:
        def action() -> None:
            if (response := platform.http.get(path, headers=headers)).is_error:
                raise SystemExit(f"{path} failed: {response.status_code}")

        return action

    configuration = "/api/v1/sdk/configuration"
    actions = {
        "Read one flag": get(state),
        f"List {FLAGS} flags": get(f"{platform.environment}/flags?limit=100"),
        "Download the configuration": get(configuration, sdk_headers),
        "Ask for a newer one; there is none": get(configuration, unchanged),
    }
    for name, action in actions.items():
        action()
        report(name, [timed(action) for _ in range(200)])
    report("Change a flag", [timed(platform.change) for _ in range(100)])
    with ThreadPoolExecutor(10) as pool:
        start = time.perf_counter()
        times = list(pool.map(lambda _: timed(actions["Read one flag"]), range(400)))
        seconds = time.perf_counter() - start
    report("Read one flag, 10 at the same time", times)
    print(f"  {len(times) / seconds:.0f} requests per second")


def measure_sdk(platform: Platform) -> None:
    print("\nSDK")
    report(f"Start: connect and load {FLAGS} flags", [timed(platform.sdk) for _ in range(50)])
    client = platform.sdk()
    wait(lambda: client.receives_updates)
    times = []
    for _ in range(50):
        version = client.config_version or 0
        start = time.perf_counter()
        platform.change()
        wait(lambda version=version: (client.config_version or 0) > version)  # type: ignore[misc]
        times.append(time.perf_counter() - start)
        time.sleep(0.137)  # Not in step with the backend's own rhythm.
    report("From saving a change until the SDK uses it", times)


def measure_recovery(platform: Platform) -> None:
    print("\nFrom the end of an outage until 10 SDKs use a change that they missed")
    link = Link(platform.url)
    clients = [platform.sdk(link.url) for _ in range(10)]
    for outage, repetitions in ((1, 5), (5, 3), (20, 2)):
        times: list[float] = []
        for _ in range(repetitions):
            wait(lambda: all(client.receives_updates for client in clients))
            link.cut()
            platform.change()
            version = platform.version()
            time.sleep(outage)
            start = time.perf_counter()
            link.restore()
            waiting = set(range(len(clients)))
            while waiting:
                for index in list(waiting):
                    if clients[index].config_version == version:
                        waiting.remove(index)
                        times.append(time.perf_counter() - start)
                time.sleep(0.001)
        report(f"Outage of {outage} s", times)


async def measure_connections(platform: Platform, count: int) -> None:
    """Connect many simple clients that only listen, and measure when each hears of a change."""
    address = urlsplit(platform.url)
    request = (
        f"GET /api/v1/sdk/events HTTP/1.1\r\nHost: {address.netloc}\r\n"
        f"Authorization: Bearer {platform.key}\r\n\r\n"
    ).encode()
    ready = asyncio.Semaphore(0)
    received: list[float] = []
    limit = asyncio.Semaphore(50)  # Connect gradually, like applications would.

    async def listen() -> None:
        async with limit:
            reader, writer = await asyncio.open_connection(address.hostname, address.port or 80)
            writer.write(request)
            await reader.readuntil(b"data: ")
            await reader.readline()
        ready.release()
        try:
            await reader.readuntil(b"data: ")
            received.append(time.perf_counter())
            ready.release()
            await reader.read()
        finally:
            writer.close()

    tasks = [asyncio.create_task(listen()) for _ in range(count)]
    start = time.perf_counter()
    for _ in tasks:
        await asyncio.wait_for(ready.acquire(), 60)
    connected = time.perf_counter() - start
    await asyncio.sleep(6)  # Includes one report to the dashboard.
    memory = await asyncio.to_thread(platform.memory_mib)
    reading = [
        await asyncio.to_thread(timed, lambda: platform.http.get(f"{platform.environment}/flags"))
        for _ in range(50)
    ]
    start = time.perf_counter()
    await asyncio.to_thread(platform.change)
    for _ in tasks:
        await asyncio.wait_for(ready.acquire(), 60)
    report(f"{count} connections: change announced", [moment - start for moment in received])
    print(
        f"  connected in {connected:.1f} s, backend uses {memory:.0f} MiB,"
        f" listing flags takes {statistics.median(reading) * 1000:.1f} ms"
    )
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    default = os.environ.get("CONFIGMESH_URL", "http://127.0.0.1:8000")
    parser.add_argument("--configmesh-url", default=default)
    platform = Platform(parser.parse_args().configmesh_url)
    _, most = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (most, most))

    print(f"Backend memory at the start: {platform.memory_mib():.0f} MiB")
    measure_api(platform)
    measure_sdk(platform)
    measure_recovery(platform)
    print("\nMany connected SDKs")
    for count in (100, 500, 1000):
        asyncio.run(measure_connections(platform, count))


if __name__ == "__main__":
    main()
