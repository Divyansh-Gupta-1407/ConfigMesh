"""Protection against lost edits, and restoring earlier versions."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any

import httpx2
import pytest
from sqlalchemy import Engine, text

from tests.integration.conftest import Tenant

STATE = "/environments/production/flags/{}"
ROLLBACK = "/environments/production/rollback"
RULE = {
    "key": "beta",
    "condition": {"attribute": "groups", "operator": "contains", "value": "beta"},
    "rollout_percentage": 100,
}


@pytest.fixture(autouse=True)
def _environment(tenant: Tenant) -> None:
    tenant.add_environment("production")


def roll_back(tenant: Tenant, version: int, status: int = 200) -> Any:
    current = tenant.configuration("production")["version"]
    return tenant.post(ROLLBACK, {"version": version, "expected_version": current}, status)


def flags(tenant: Tenant, version: int | None = None) -> Any:
    path = "configuration" if version is None else f"versions/{version}"
    return tenant.get(f"/environments/production/{path}")["snapshot"]["flags"]


# Revisions


def test_edit_based_on_old_data_is_refused(tenant: Tenant) -> None:
    assert tenant.add_flag("flag")["revision"] == 1
    state = STATE.format("flag")
    seen_by_both = tenant.get(state)["revision"]
    first = tenant.patch(state, {"rollout_percentage": 5, "expected_revision": seen_by_both})
    assert first["revision"] == seen_by_both + 1

    conflict = tenant.patch(
        state, {"rollout_percentage": 90, "expected_revision": seen_by_both}, 409
    )
    assert "revision 2" in conflict["detail"]
    assert tenant.get(state)["rollout_percentage"] == 5
    assert tenant.configuration("production")["version"] == 3

    tenant.patch("/flags/flag", {"name": "A", "expected_revision": 1})
    tenant.patch("/flags/flag", {"name": "B", "expected_revision": 1}, 409)
    assert tenant.get("/flags/flag")["name"] == "A"


def test_edits_of_different_items_do_not_conflict(tenant: Tenant) -> None:
    tenant.add_environment("staging")
    tenant.add_flag("one")
    tenant.add_flag("two")
    for path in (STATE.format("one"), STATE.format("two"), "/environments/staging/flags/one"):
        tenant.patch(path, {"enabled": True, "expected_revision": 1})
    tenant.patch("/flags/one", {"name": "One", "expected_revision": 1})


def test_edit_without_effect_keeps_the_revision(tenant: Tenant) -> None:
    tenant.add_flag("flag")
    body = {"enabled": False, "value": True, "expected_revision": 1}
    assert tenant.patch(STATE.format("flag"), body)["revision"] == 1


@pytest.mark.parametrize(
    "body",
    [{"enabled": True}, {"expected_revision": 1}, {"enabled": True, "expected_revision": None}],
)
def test_incomplete_edit_is_rejected(tenant: Tenant, body: dict[str, Any]) -> None:
    tenant.add_flag("flag")
    tenant.patch(STATE.format("flag"), body, 422)
    assert tenant.get(STATE.format("flag"))["revision"] == 1


def together(actions: list[Callable[[], httpx2.Response]]) -> list[int]:
    barrier = Barrier(len(actions))

    def run(action: Callable[[], httpx2.Response]) -> int:
        barrier.wait(timeout=10)
        return action().status_code

    with ThreadPoolExecutor(len(actions)) as executor:
        return sorted(executor.map(run, actions, timeout=30))


def test_only_one_of_several_simultaneous_edits_wins(tenant: Tenant) -> None:
    tenant.add_flag("flag")
    url = f"/api/v1/organizations/{tenant.id}{STATE.format('flag')}"

    def edit(percentage: int) -> Callable[[], httpx2.Response]:
        body = {"rollout_percentage": percentage, "expected_revision": 1}
        return lambda: tenant.client.patch(url, json=body)

    assert together([edit(number) for number in range(10)]) == [200] + [409] * 9
    assert tenant.get(STATE.format("flag"))["revision"] == 2
    assert tenant.configuration("production")["version"] == 3


# Rollback


def test_rollback_restores_states_in_a_new_version(tenant: Tenant) -> None:
    tenant.add_flag("limit", value_type="number", default_value=1)
    good = {"enabled": True, "value": 5, "rollout_percentage": 20, "rules": [RULE]}
    tenant.edit(STATE.format("limit"), good)
    history = [tenant.get(f"/environments/production/versions/{n}") for n in (1, 2, 3)]
    bad = {"enabled": False, "value": 99, "rollout_percentage": 100, "rules": []}
    tenant.edit(STATE.format("limit"), bad)

    result = roll_back(tenant, 3)

    assert result == {"version": 5, "restored_version": 3, "differences": []}
    current = tenant.configuration("production")
    assert current["snapshot"] == history[2]["snapshot"]
    assert (current["change_type"], current["restored_version"]) == ("rolled_back", 3)
    state = tenant.get(STATE.format("limit"))
    assert {name: state[name] for name in good} == good, "the editable state changed as well"
    # Nothing in the history changed, and the rolled back version is still there.
    assert [tenant.get(f"/environments/production/versions/{n}") for n in (1, 2, 3)] == history
    assert flags(tenant, 4)["limit"]["value"] == 99


def test_rollback_can_be_undone(tenant: Tenant) -> None:
    tenant.add_flag("flag")
    tenant.edit(STATE.format("flag"), {"enabled": True})
    roll_back(tenant, 2)
    assert flags(tenant)["flag"]["enabled"] is False
    assert roll_back(tenant, 3)["version"] == 5
    assert flags(tenant)["flag"]["enabled"] is True


def test_rollback_reports_what_it_does_not_restore(tenant: Tenant) -> None:
    tenant.add_flag("archived")
    tenant.add_flag("limit", value_type="number", default_value=1)
    before = tenant.configuration("production")["version"]
    tenant.add_flag("later")
    tenant.edit(STATE.format("later"), {"enabled": True})
    tenant.edit("/flags/limit", {"default_value": 2})
    tenant.delete("/flags/archived")

    assert roll_back(tenant, before)["differences"] == [
        {"flag_key": "archived", "reason": "archived"},
        {"flag_key": "later", "reason": "created_later"},
        {"flag_key": "limit", "reason": "default_value_changed"},
    ]
    current = flags(tenant)
    assert set(current) == {"later", "limit"}
    assert current["later"]["enabled"] is False
    assert current["limit"]["default_value"] == 2


def test_rollback_changes_only_its_environment(tenant: Tenant, other_tenant: Tenant) -> None:
    tenant.add_environment("staging")
    tenant.add_flag("flag")
    tenant.edit(STATE.format("flag"), {"enabled": True})
    tenant.edit("/environments/staging/flags/flag", {"enabled": True})
    roll_back(tenant, 2)
    assert tenant.configuration("staging")["version"] == 3
    assert tenant.get("/environments/staging/flags/flag")["enabled"] is True
    other_tenant.post(ROLLBACK, {"version": 1, "expected_version": 1}, 404)


def test_rollback_without_effect_creates_no_version(tenant: Tenant) -> None:
    tenant.add_flag("flag")
    assert roll_back(tenant, 2)["version"] == 2


def test_rollback_is_refused_if_the_environment_changed(tenant: Tenant) -> None:
    tenant.add_flag("flag")
    tenant.edit(STATE.format("flag"), {"enabled": True})
    tenant.post(ROLLBACK, {"version": 1, "expected_version": 2}, 409)
    tenant.post(ROLLBACK, {"version": 9, "expected_version": 3}, 404)
    tenant.post(ROLLBACK, {"version": 1}, 422)
    assert flags(tenant)["flag"]["enabled"] is True


def test_edit_started_before_a_rollback_is_refused(tenant: Tenant) -> None:
    tenant.add_flag("flag")
    revision = tenant.edit(STATE.format("flag"), {"enabled": True})["revision"]
    roll_back(tenant, 2)
    body = {"rollout_percentage": 50, "expected_revision": revision}
    tenant.patch(STATE.format("flag"), body, 409)


def test_rollback_to_a_snapshot_without_rollout_fields(tenant: Tenant, engine: Engine) -> None:
    """Snapshots saved before Phase 2 have schema version 1."""
    tenant.add_flag("flag")
    tenant.edit(STATE.format("flag"), {"enabled": True, "rollout_percentage": 5, "rules": [RULE]})
    environment_id = tenant.get("/environments/production")["id"]
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO configuration_versions"
                " (environment_id, version, change_type, snapshot)"
                " VALUES (CAST(:id AS uuid), 4, 'flag_updated',"
                """ '{"schema_version": 1, "flags": {"flag": {"value_type": "boolean","""
                """ "enabled": true, "value": true, "default_value": false}}}')"""
            ).bindparams(id=environment_id)
        )
    assert roll_back(tenant, 4)["version"] == 5
    restored = flags(tenant)["flag"]
    assert (restored["enabled"], restored["rollout_percentage"], restored["rules"]) == (
        True,
        100,
        [],
    )


def test_rollback_is_announced_like_any_change(tenant: Tenant, engine: Engine) -> None:
    tenant.add_flag("flag")
    tenant.edit(STATE.format("flag"), {"enabled": True})
    roll_back(tenant, 2)
    environment_id = tenant.get("/environments/production")["id"]
    with engine.connect() as connection:
        versions = connection.scalars(
            text(
                "SELECT (payload->>'version')::int FROM outbox_events"
                " WHERE environment_id = :id ORDER BY id"
            ),
            {"id": environment_id},
        ).all()
    assert versions == [1, 2, 3, 4]
