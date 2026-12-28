"""Simultaneous writes against real PostgreSQL."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any

from tests.integration.conftest import Tenant


def run_together(actions: list[Callable[[], Any]]) -> None:
    """Start all actions at the same moment and re-raise any failure."""
    barrier = Barrier(len(actions))

    def run(action: Callable[[], Any]) -> None:
        barrier.wait(timeout=10)
        action()

    with ThreadPoolExecutor(len(actions)) as executor:
        for future in [executor.submit(run, action) for action in actions]:
            future.result(timeout=30)


def test_simultaneous_updates_lose_no_change_and_skip_no_version(tenant: Tenant) -> None:
    tenant.add_environment("production")
    keys = [f"flag-{number}" for number in range(20)]
    for key in keys:
        tenant.add_flag(key)

    def enable(key: str) -> Callable[[], Any]:
        return lambda: tenant.patch(f"/environments/production/flags/{key}", {"enabled": True})

    run_together([enable(key) for key in keys])

    versions = tenant.get("/environments/production/versions?limit=100")["items"]
    assert [item["version"] for item in versions] == list(range(41, 0, -1))
    flags = tenant.configuration("production")["snapshot"]["flags"]
    assert all(flags[key]["enabled"] for key in keys)


def test_flags_and_environments_created_together_are_all_connected(tenant: Tenant) -> None:
    flags = [f"flag-{number}" for number in range(8)]
    environments = [f"env-{number}" for number in range(8)]

    def add_flag(key: str) -> Callable[[], Any]:
        return lambda: tenant.add_flag(key)

    def add_environment(key: str) -> Callable[[], Any]:
        return lambda: tenant.add_environment(key)

    run_together([add_flag(key) for key in flags] + [add_environment(key) for key in environments])

    for environment in environments:
        assert set(tenant.configuration(environment)["snapshot"]["flags"]) == set(flags)
