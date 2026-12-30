from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import SessionTransaction

from app.core.config import Settings
from app.main import create_app
from tests.integration.conftest import Tenant, administrator_headers

STATE = "/environments/production/flags/{}"


@pytest.fixture
def tenant(tenant: Tenant) -> Tenant:
    tenant.add_environment("development")
    tenant.add_environment("production")
    return tenant


def test_flag_starts_disabled_and_is_enabled_per_environment(tenant: Tenant) -> None:
    flag = tenant.add_flag("new_payment_gateway")
    assert flag["value_type"] == "boolean"
    assert flag["default_value"] is False

    assert tenant.get(STATE.format("new_payment_gateway"))["enabled"] is False
    updated = tenant.edit(STATE.format("new_payment_gateway"), {"enabled": True})
    assert updated["enabled"] is True

    def enabled_in(environment: str) -> Any:
        flags = tenant.configuration(environment)["snapshot"]["flags"]
        return flags["new_payment_gateway"]["enabled"]

    assert enabled_in("production") is True
    assert enabled_in("development") is False
    assert tenant.configuration("development")["version"] == 2


def test_typed_flag_carries_a_value_per_environment(tenant: Tenant) -> None:
    tenant.add_flag("payment-timeout", value_type="number", default_value=30)
    tenant.edit(STATE.format("payment-timeout"), {"enabled": True, "value": 60})
    snapshot = tenant.configuration("production")["snapshot"]
    assert snapshot["flags"]["payment-timeout"] == {
        "value_type": "number",
        "enabled": True,
        "value": 60,
        "default_value": 30,
        "rollout_percentage": 100,
        "rules": [],
    }
    page = tenant.get("/environments/production/flags")
    assert [(item["flag_key"], item["value"]) for item in page["items"]] == [
        ("payment-timeout", 60)
    ]


def test_history_keeps_every_version(tenant: Tenant) -> None:
    tenant.add_flag("flag")
    tenant.edit(STATE.format("flag"), {"enabled": True})
    before = tenant.get("/environments/production/versions/3")
    tenant.edit(STATE.format("flag"), {"enabled": False})

    assert tenant.get("/environments/production/versions/3") == before
    page = tenant.get("/environments/production/versions?limit=3")
    assert page["total"] == 4
    assert [(item["version"], item["change_type"]) for item in page["items"]] == [
        (4, "flag_updated"),
        (3, "flag_updated"),
        (2, "flag_created"),
    ]
    assert page["items"][0]["flag_key"] == "flag"
    assert "snapshot" not in page["items"][0]
    tenant.get("/environments/production/versions/5", 404)
    tenant.get("/environments/production/versions/0", 422)
    tenant.get("/environments/production/versions/99999999999", 422)


def test_changes_without_effect_create_no_version(tenant: Tenant) -> None:
    tenant.add_flag("flag")
    tenant.edit(STATE.format("flag"), {"enabled": False, "value": True})
    tenant.edit("/flags/flag", {"name": "New name", "description": "Text"})
    assert tenant.get("/flags/flag")["description"] == "Text"
    assert tenant.configuration("production")["version"] == 2


def test_new_default_value_is_published_to_every_environment(tenant: Tenant) -> None:
    tenant.add_flag("limit", value_type="number", default_value=1)
    tenant.edit("/flags/limit", {"default_value": 2})
    for environment in ("development", "production"):
        configuration = tenant.configuration(environment)
        assert configuration["version"] == 3
        assert configuration["snapshot"]["flags"]["limit"]["default_value"] == 2


def test_change_from_one_to_true_is_saved(tenant: Tenant) -> None:
    """Python and SQLAlchemy consider {"a": 1} and {"a": True} equal."""
    tenant.add_flag("settings", value_type="json", default_value={"a": 1})
    tenant.edit(STATE.format("settings"), {"value": {"a": True}})
    tenant.edit("/flags/settings", {"default_value": {"a": True}})
    assert tenant.get(STATE.format("settings"))["value"]["a"] is True
    saved = tenant.configuration("production")["snapshot"]["flags"]["settings"]
    assert saved["value"]["a"] is True
    assert saved["default_value"]["a"] is True


def test_archived_flag_leaves_snapshots_but_keeps_history(tenant: Tenant) -> None:
    tenant.add_flag("flag")
    tenant.delete("/flags/flag")
    tenant.delete("/flags/flag")  # Repeating the request is harmless.

    configuration = tenant.configuration("production")
    assert configuration["version"] == 3
    assert configuration["change_type"] == "flag_archived"
    assert configuration["snapshot"]["flags"] == {}
    old = tenant.get("/environments/production/versions/2")
    assert "flag" in old["snapshot"]["flags"]

    assert tenant.get("/flags")["total"] == 0
    assert tenant.get("/flags?include_archived=true")["total"] == 1
    assert tenant.get("/flags/flag")["archived_at"] is not None
    tenant.edit("/flags/flag", {"name": "x"}, 409)
    tenant.edit(STATE.format("flag"), {"enabled": True}, 409)
    tenant.post("/flags", {"key": "flag", "name": "Reused"}, 409)


@pytest.mark.parametrize(
    "fields",
    [
        {"value_type": "number"},
        {"value_type": "number", "default_value": "30"},
        {"value_type": "unknown", "default_value": 1},
        {"default_value": True},
        {"default_value": None},
        {"description": None},
    ],
)
def test_invalid_flag_is_rejected(tenant: Tenant, fields: dict[str, Any]) -> None:
    tenant.post("/flags", {"key": "flag", "name": "Flag", **fields}, 422)
    assert tenant.get("/flags")["total"] == 0


@pytest.mark.parametrize(
    "body", [{}, {"enabled": None}, {"enabled": "yes"}, {"value": False}, {"rollout": 5}]
)
def test_invalid_state_changes_nothing(tenant: Tenant, body: dict[str, Any]) -> None:
    tenant.add_flag("flag")
    tenant.edit(STATE.format("flag"), body, 422)
    assert tenant.configuration("production")["version"] == 2


def test_valid_field_is_not_saved_when_another_is_invalid(tenant: Tenant) -> None:
    tenant.add_flag("limit", value_type="number", default_value=1)
    tenant.edit(STATE.format("limit"), {"enabled": True, "value": "x"}, 422)
    assert tenant.get(STATE.format("limit"))["enabled"] is False


@pytest.mark.parametrize(
    "value",
    ["NaN", "Infinity", "1e999", "1" + "0" * 400, '"\\u0000"', '"\\ud800"', "[" * 500 + "]" * 500],
)
@pytest.mark.parametrize("name", ['"name": "x",', ""])
def test_unusual_json_is_a_client_error(tenant: Tenant, value: str, name: str) -> None:
    body = f'{{"key": "flag", {name} "value_type": "json", "default_value": {{"a": {value}}}}}'
    response = tenant.client.post(
        f"/api/v1/organizations/{tenant.id}/flags",
        content=body,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code in (400, 422), response.text


def test_failed_commit_is_reported(
    settings: Settings, tenant: Tenant, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: Any, **kwargs: Any) -> None:
        raise OperationalError("COMMIT", {}, Exception("connection lost"))

    headers = administrator_headers(settings)
    with (
        TestClient(create_app(settings), headers=headers) as client,
        monkeypatch.context() as patch,
    ):
        patch.setattr(SessionTransaction, "commit", fail)
        response = client.post(
            f"/api/v1/organizations/{tenant.id}/flags", json={"key": "lost", "name": "Lost"}
        )
    assert response.status_code == 503
    tenant.get("/flags/lost", 404)
