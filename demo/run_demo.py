"""Demonstrates ConfigMesh in 15 steps, with the real backend, which must be running.

Creates a new organization and starts the demo services, with two instances of the Order
Service. Every step checks its result, so this is also the end-to-end test: the program
fails if anything is not as it should be.
"""

import argparse
import getpass
import os
import time
from collections.abc import Sequence
from dataclasses import dataclass
from functools import partial
from tempfile import TemporaryDirectory
from typing import Any
from uuid import uuid4

import httpx2

from services import Link, running

FLAG_KEY = "new_payment_gateway"
USERS = [f"user_{number}" for number in range(1, 101)]
# Longer than the 30 seconds after which an SDK tries again at the latest.
PATIENCE_SECONDS = 40


def send(method: str, url: str, body: Any = None, headers: dict[str, str] | None = None) -> Any:
    response = httpx2.request(method, url, json=body, headers=headers, timeout=10)
    if response.is_error:
        raise SystemExit(f"{method} {url} failed: {response.status_code} {response.text}")
    return response.json() if response.content else None


def log_in(api: str) -> dict[str, str]:
    """Return the headers of a platform administrator, who may create an organization."""
    email = os.environ.get("CONFIGMESH_EMAIL") or input("ConfigMesh email: ")
    password = os.environ.get("CONFIGMESH_PASSWORD") or getpass.getpass("Password: ")
    token = send("POST", f"{api}/auth/login", {"email": email, "password": password})["token"]
    return {"Authorization": f"Bearer {token}"}


def check(correct: bool, statement: str) -> None:
    print(f"   {'ok' if correct else 'WRONG'}: {statement}")
    if not correct:
        raise SystemExit("The demonstration failed.")


@dataclass
class Orders:
    """What happened when every user placed one order."""

    new: set[str]
    failed: set[str]
    version: int | None


def place_orders(order_url: str) -> Orders:
    orders = Orders(set(), set(), None)
    with httpx2.Client(base_url=order_url, timeout=10) as client:
        for user_id in USERS:
            body = {"user_id": user_id, "amount_cents": 1000}
            response = client.post("/orders", json=body)
            if response.status_code == 502:  # The payment failed.
                orders.failed.add(user_id)
                continue
            order = response.raise_for_status().json()
            orders.version = order["decision"]["config_version"]
            if order["gateway"] == "new":
                orders.new.add(user_id)
    return orders


def place_orders_everywhere(order_urls: Sequence[str]) -> Orders:
    """Place the same orders at every instance, which must all decide the same."""
    first, *others = [place_orders(url) for url in order_urls]
    failed = f", and {len(first.failed)} payments fail" if first.failed else ""
    print(f"   {len(first.new)} of {len(USERS)} users pay through the new gateway{failed}")
    check(all(other == first for other in others), "every instance chose the same users")
    return first


def wait_for_version(order_urls: Sequence[str], version: int) -> None:
    """Wait until every Order Service has loaded a version."""
    start = time.perf_counter()
    for url in order_urls:
        while (send("GET", f"{url}/configuration")["config_version"] or 0) < version:
            if time.perf_counter() - start > PATIENCE_SECONDS:
                check(False, f"{url} received version {version}")
            time.sleep(0.005)
    milliseconds = (time.perf_counter() - start) * 1000
    check(
        True, f"version {version} is in use at {len(order_urls)} instances ({milliseconds:.0f} ms)"
    )


class Administrator:
    """Changes the flag in Production, like a person would in the dashboard."""

    def __init__(self, api: str) -> None:
        # Only for ConfigMesh. The other services must not see these headers.
        self.manage = partial(send, headers=log_in(api))
        key = f"demo-{uuid4().hex[:8]}"
        organization = self.manage("POST", f"{api}/organizations", {"key": key, "name": key})
        self.organization = organization["name"]
        self.base = f"{api}/organizations/{organization['id']}"
        self.production = f"{self.base}/environments/production"

    def version(self) -> int:
        version: int = self.manage("GET", f"{self.production}/configuration")["version"]
        return version

    def change(self, **state: Any) -> int:
        """Change the flag and return the new version."""
        url = f"{self.production}/flags/{FLAG_KEY}"
        revision = self.manage("GET", url)["revision"]
        self.manage("PATCH", url, {"expected_revision": revision, **state})
        return self.version()

    def roll_back(self, version: int) -> int:
        body = {"version": version, "expected_version": self.version()}
        new: int = self.manage("POST", f"{self.production}/rollback", body)["version"]
        return new


def demonstrate(configmesh_url: str, cache_directory: str, pause: bool) -> None:
    number = 0

    def step(title: str) -> None:
        nonlocal number
        number += 1
        if pause and number > 1:
            input("\nPress Enter to continue ")
        print(f"\n{number}. {title}")

    step("Create an organization")
    administrator = Administrator(f"{configmesh_url}/api/v1")
    manage, base = administrator.manage, administrator.base
    print(f"   {administrator.organization}")

    step("Create Development, Staging and Production")
    for key in ("development", "staging", "production"):
        manage("POST", f"{base}/environments", {"key": key, "name": key.title()})
    environments = [item["name"] for item in manage("GET", f"{base}/environments")["items"]]
    print(f"   {', '.join(environments)}")

    step(f"Create the flag {FLAG_KEY}")
    manage("POST", f"{base}/flags", {"key": FLAG_KEY, "name": "New payment gateway"})
    state = manage("GET", f"{administrator.production}/flags/{FLAG_KEY}")
    check(not state["enabled"], "a new flag is off everywhere")

    step("Start the Order Service with the C++ SDK, in two instances")
    api_key = manage("POST", f"{administrator.production}/api-keys", {"name": "Order Service"})
    link = Link(configmesh_url)
    settings = {
        "ORDER_SERVICE_CONFIGMESH_URL": link.url,
        "ORDER_SERVICE_CONFIGMESH_API_KEY": api_key["key"],
        "ORDER_SERVICE_CONFIGMESH_CACHE_DIRECTORY": cache_directory,
        "ORDER_SERVICE_USER_SERVICE_URL": "http://127.0.0.1:8001",
        "ORDER_SERVICE_PAYMENT_SERVICE_URL": "http://127.0.0.1:8003",
    }
    with (
        running("user_service", 8001),
        running("payment_service", 8003) as payment_url,
        running("order_service", 8002, settings) as first,
    ):
        with running("order_service", 8004, settings) as second:
            instances = [first, second]
            wait_for_version(instances, administrator.version())

            step("Switch the flag on for 0% of users")
            safe_version = administrator.change(enabled=True, rollout_percentage=0)
            wait_for_version(instances, safe_version)
            check(not place_orders_everywhere(instances).new, "everybody uses the legacy gateway")

            step("Increase the rollout to 5%")
            wait_for_version(instances, administrator.change(rollout_percentage=5))
            five = place_orders_everywhere(instances)

            step("The same users are chosen every time")
            check(place_orders_everywhere(instances) == five, "the second round equals the first")

            step("Increase the rollout to 20%")
            start = time.perf_counter()
            version = administrator.change(rollout_percentage=20)

            step("The change reaches every instance")
            wait_for_version(instances, version)
            print(
                f"   {(time.perf_counter() - start) * 1000:.0f} ms after the change was requested"
            )
            twenty = place_orders_everywhere(instances)
            check(five.new < twenty.new, "the users of the 5% are still included")
            staging = manage("GET", f"{base}/environments/staging/flags/{FLAG_KEY}")
            check(not staging["enabled"], "Staging did not change")

            step("ConfigMesh becomes unreachable, and one instance stops")
            link.cut()
        missed = administrator.change(rollout_percentage=50)
        print(f"   Meanwhile, somebody changes the rollout to 50% (version {missed})")

        step("The last known configuration stays in use")
        check(place_orders(first) == twenty, f"the running instance still uses version {version}")
        with running("order_service", 8004, settings) as second:
            check(
                place_orders(second) == twenty,
                "the restarted instance uses the same version, from its copy on disk",
            )
            instances = [first, second]

            step("The connection returns")
            link.restore()
            wait_for_version(instances, missed)
            fifty = place_orders_everywhere(instances)
            check(twenty.new < fifty.new, "the missed change is now in use")

            step("The new payment gateway fails")
            send("PUT", f"{payment_url}/gateways/new", {"working": False})
            broken = place_orders_everywhere(instances)
            check(broken.failed == fifty.new, "only users of the new gateway are affected")

            step(f"Roll back to version {safe_version}, with 0%")
            wait_for_version(instances, administrator.roll_back(safe_version))
            restored = place_orders_everywhere(instances)
            check(not restored.failed, "all orders work, although the new gateway still fails")

    step("Look at the history and the audit log")
    history = manage("GET", f"{administrator.production}/versions")["items"]
    for item in reversed(history):
        restored_from = item["restored_version"]
        suffix = f" to version {restored_from}" if restored_from else ""
        print(f"   Version {item['version']}: {item['change_type']}{suffix}")
    check(history[0]["restored_version"] == safe_version, "the rollback is a new version")
    entries = manage("GET", f"{base}/audit-log?limit=100")
    print(f"   The audit log has {entries['total']} entries. The newest:")
    for entry in entries["items"][:3]:
        print(f"   {entry['created_at'][:19]}  {entry['action']}  {entry['actor_email']}")

    print(f"\nDone. Look at {administrator.organization} in the dashboard to see the result.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    default = os.environ.get("CONFIGMESH_URL", "http://127.0.0.1:8000")
    parser.add_argument("--configmesh-url", default=default)
    parser.add_argument("--pause", action="store_true", help="wait for Enter before each step")
    arguments = parser.parse_args()
    try:
        httpx2.get(f"{arguments.configmesh_url}/health", timeout=5).raise_for_status()
    except httpx2.HTTPError:
        raise SystemExit(
            f"The ConfigMesh backend is not running at {arguments.configmesh_url}"
        ) from None
    with TemporaryDirectory() as cache_directory:
        demonstrate(arguments.configmesh_url, cache_directory, arguments.pause)


if __name__ == "__main__":
    main()
