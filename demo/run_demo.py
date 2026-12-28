"""Demonstrates local evaluation with the real ConfigMesh backend, which must be running.

Creates a new organization, starts the three services and places orders.
"""

import argparse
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


def place_orders(order_url: str) -> set[str]:
    """Place one order per user and return the users who got the new gateway."""
    chosen = set()
    versions = set()
    for user_id in USERS:
        order = send("POST", f"{order_url}/orders", {"user_id": user_id, "amount_cents": 1000})
        versions.add(order["decision"]["config_version"])
        if order["gateway"] == "new":
            chosen.add(user_id)
    print(f"  {len(chosen):3} of {len(USERS)} users on the new gateway, using version {versions}")
    return chosen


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
        running("order_service", 8002, order_settings) as order_url,
    ):

        def change(description: str, **state: Any) -> None:
            print(f"\n{description}")
            send("PATCH", flag_url, state)
            send("POST", f"{order_url}/configuration/refresh")

        print("\nFlag disabled")
        place_orders(order_url)

        change("Rollout 5%", enabled=True, rollout_percentage=5)
        first = place_orders(order_url)

        change("Rollout 20%", rollout_percentage=20)
        second = place_orders(order_url)
        print(f"  Everyone from the 5% group is still included: {first <= second}")

        beta = {"attribute": "groups", "operator": "contains", "value": "beta"}
        change(
            "Rollout 0%, except beta testers",
            rollout_percentage=0,
            rules=[{"key": "beta-testers", "condition": beta}],
        )
        place_orders(order_url)

        print("\nFlag disabled in ConfigMesh, but the Order Service is not refreshed yet")
        send("PATCH", flag_url, {"enabled": False})
        place_orders(order_url)
        print("  It still uses its copy in memory. Phase 4 will deliver changes automatically.")

        print("\nAfter a refresh")
        send("POST", f"{order_url}/configuration/refresh")
        place_orders(order_url)


if __name__ == "__main__":
    main()
