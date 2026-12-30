"""Demonstrates live updates with the real ConfigMesh backend, which must be running.

Creates a new organization, starts the services, with two instances of the Order Service,
changes a rollout while orders are placed, and finally rolls back.
"""

import argparse
import time
from typing import Any
from uuid import uuid4

import httpx2

from services import running

FLAG_KEY = "new_payment_gateway"
USERS = [f"user_{number}" for number in range(1, 101)]


def send(method: str, url: str, body: Any = None) -> Any:
    response = httpx2.request(method, url, json=body, timeout=10)
    if response.is_error:
        raise SystemExit(f"{method} {url} failed: {response.status_code} {response.text}")
    return response.json()


def wait_for_version(order_urls: list[str], version: int) -> None:
    """Wait until every Order Service has loaded a version."""
    for url in order_urls:
        deadline = time.monotonic() + 40  # Longer than the regular check of the SDK.
        while (send("GET", f"{url}/configuration")["config_version"] or 0) < version:
            if time.monotonic() > deadline:
                raise SystemExit(f"{url} did not receive version {version}")
            time.sleep(0.005)


def place_orders(order_urls: list[str]) -> set[str]:
    """Place one order per user at every instance and return who got the new gateway."""
    chosen: list[set[str]] = []
    for url in order_urls:
        orders = [
            send("POST", f"{url}/orders", {"user_id": user_id, "amount_cents": 1000})
            for user_id in USERS
        ]
        chosen.append({order["user_id"] for order in orders if order["gateway"] == "new"})
    agree = all(users == chosen[0] for users in chosen)
    print(f"  {len(chosen[0]):3} of {len(USERS)} users on the new gateway")
    print(f"  All instances chose the same users: {agree}")
    return chosen[0]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--configmesh-url", default="http://127.0.0.1:8000")
    configmesh_url = parser.parse_args().configmesh_url
    try:
        httpx2.get(f"{configmesh_url}/health", timeout=5).raise_for_status()
    except httpx2.HTTPError:
        raise SystemExit(f"The ConfigMesh backend is not running at {configmesh_url}") from None

    organizations = f"{configmesh_url}/api/v1/organizations"
    organization = send("POST", organizations, {"key": f"demo-{uuid4().hex[:8]}", "name": "Demo"})
    base = f"{organizations}/{organization['id']}"
    send("POST", f"{base}/environments", {"key": "production", "name": "Production"})
    send("POST", f"{base}/flags", {"key": FLAG_KEY, "name": "New payment gateway"})
    flag_url = f"{base}/environments/production/flags/{FLAG_KEY}"
    print(f"Created organization {organization['key']} ({organization['id']})")

    order_settings = {
        "ORDER_SERVICE_CONFIGMESH_URL": configmesh_url,
        "ORDER_SERVICE_CONFIGMESH_ORGANIZATION_ID": organization["id"],
        "ORDER_SERVICE_USER_SERVICE_URL": "http://127.0.0.1:8001",
        "ORDER_SERVICE_PAYMENT_SERVICE_URL": "http://127.0.0.1:8003",
    }
    with (
        running("user_service", 8001),
        running("payment_service", 8003),
        running("order_service", 8002, order_settings) as first,
        running("order_service", 8004, order_settings) as second,
    ):
        order_urls = [first, second]

        def change(description: str, **state: Any) -> None:
            print(f"\n{description}")
            revision = send("GET", flag_url)["revision"]
            send("PATCH", flag_url, {"expected_revision": revision, **state})
            wait_for_change()

        def wait_for_change() -> None:
            start = time.perf_counter()
            version = send("GET", f"{base}/environments/production/configuration")["version"]
            wait_for_version(order_urls, version)
            milliseconds = (time.perf_counter() - start) * 1000
            print(f"  Version {version} reached both instances after {milliseconds:.0f} ms")

        print("\nFlag disabled")
        place_orders(order_urls)

        change("Rollout 5%", enabled=True, rollout_percentage=5)
        five = place_orders(order_urls)

        change("Rollout 20%", rollout_percentage=20)
        twenty = place_orders(order_urls)
        good_version = send("GET", f"{base}/environments/production/configuration")["version"]
        print(f"  Everyone from the 5% group is still included: {five <= twenty}")

        beta = {"attribute": "groups", "operator": "contains", "value": "beta"}
        change(
            "Rollout 0%, except beta testers",
            rollout_percentage=0,
            rules=[{"key": "beta-testers", "condition": beta}],
        )
        place_orders(order_urls)

        print(f"\nRoll back to version {good_version}")
        current = send("GET", f"{base}/environments/production/configuration")["version"]
        rollback = {"version": good_version, "expected_version": current}
        send("POST", f"{base}/environments/production/rollback", rollback)
        wait_for_change()
        restored = place_orders(order_urls)
        print(f"  The same users as before: {restored == twenty}")


if __name__ == "__main__":
    main()
