from typing import Any
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from app.core.config import Settings
from app.main import create_app
from app.modules.identity.models import Role
from tests.integration.conftest import Tenant, add_user

SECRET = "s3cret-value"
OTHER = "0ther-value"
STATE = "/environments/production/flags/password"


def entries(tenant: Tenant) -> list[dict[str, Any]]:
    """Return the audit log, oldest first."""
    items: list[dict[str, Any]] = tenant.get("/audit-log?limit=100")["items"]
    return items[::-1]


def sdk_flags(tenant: Tenant) -> Any:
    response = tenant.client.get("/api/v1/sdk/configuration", headers=tenant.sdk_headers())
    assert response.status_code == 200, response.text
    return response.json()["snapshot"]["flags"]


# Audit log


def test_every_change_is_recorded_with_its_actor(settings: Settings, tenant: Tenant) -> None:
    user, headers = add_user(settings, membership=(tenant.id, Role.ORGANIZATION_ADMINISTRATOR))
    member, _ = add_user(settings)
    ana = tenant.acting_as(headers)
    ana.patch("", {"name": "Renamed"})
    ana.add_environment("production")
    ana.patch("/environments/production", {"protected": True})
    ana.add_flag("flag")
    ana.edit("/flags/flag", {"description": "Text"})
    ana.edit("/environments/production/flags/flag", {"enabled": True, "rollout_percentage": 5})
    ana.post("/environments/production/rollback", {"version": 2, "expected_version": 3}, 200)
    ana.delete("/flags/flag")
    ana.post("/members", {"email": member.email, "role": "viewer"})
    ana.patch(f"/members/{member.id}", {"role": "developer"})
    ana.delete(f"/members/{member.id}")
    key = ana.post("/environments/production/api-keys", {"name": "Orders"})
    ana.delete(f"/environments/production/api-keys/{key['id']}")

    log = entries(ana)
    assert [(entry["action"], entry["resource_id"]) for entry in log[1:]] == [
        ("organization.updated", tenant.get("")["key"]),
        ("environment.created", "production"),
        ("environment.updated", "production"),
        ("flag.created", "flag"),
        ("flag.updated", "flag"),
        ("flag_state.updated", "production/flag"),
        ("environment.rolled_back", "production"),
        ("flag.archived", "flag"),
        ("member.added", member.email),
        ("member.updated", member.email),
        ("member.removed", member.email),
        ("api_key.created", key["key_prefix"]),
        ("api_key.revoked", key["key_prefix"]),
    ]
    assert log[0]["action"] == "organization.created"
    assert {entry["actor_email"] for entry in log[1:]} == {user.email}
    assert log[6]["details"] == {
        "changes": {
            "enabled": {"from": False, "to": True},
            "rollout_percentage": {"from": 100, "to": 5},
        }
    }
    assert key["key"] not in str(log)


def test_refused_and_ineffective_changes_are_not_recorded(
    settings: Settings, tenant: Tenant
) -> None:
    tenant.add_environment("production")
    tenant.add_flag("flag")
    before = entries(tenant)
    state = "/environments/production/flags/flag"
    tenant.edit(state, {"enabled": False})
    tenant.patch(state, {"enabled": True, "expected_revision": 9}, 409)
    tenant.edit("/flags/flag", {"name": "flag"})
    tenant.patch("/environments/production", {"protected": False})
    viewer = tenant.acting_as(add_user(settings, membership=(tenant.id, Role.VIEWER))[1])
    viewer.edit(state, {"enabled": True}, 403)
    assert entries(tenant) == before


def test_audit_logs_are_separate(client: TestClient, tenant: Tenant, other_tenant: Tenant) -> None:
    tenant.add_flag("private-flag")
    assert "private-flag" not in str(entries(other_tenant))
    assert "private-flag" in client.get("/api/v1/audit-log?limit=100").text


@pytest.mark.parametrize(
    "statement", ["UPDATE audit_logs SET action = 'x'", "DELETE FROM audit_logs"]
)
def test_audit_log_cannot_be_changed(engine: Engine, tenant: Tenant, statement: str) -> None:
    with pytest.raises(DBAPIError, match="immutable"), engine.begin() as connection:
        connection.execute(text(statement))


# Sensitive values


@pytest.fixture
def password(tenant: Tenant) -> Tenant:
    tenant.add_environment("production")
    tenant.add_flag("password", value_type="string", default_value=SECRET, sensitive=True)
    return tenant


def test_only_sdks_receive_sensitive_values(password: Tenant, engine: Engine) -> None:
    created = password.get("/flags/password")
    assert (created["sensitive"], created["default_value"]) == (True, None)
    changed = password.edit(STATE, {"enabled": True, "value": OTHER})
    assert (changed["value"], changed["default_value"]) == (None, None)
    password.edit("/flags/password", {"default_value": "third-value"})

    flag = sdk_flags(password)["password"]
    assert (flag["value"], flag["default_value"]) == (OTHER, "third-value")
    assert "sensitive" not in flag

    evaluation = password.post(
        "/environments/production/evaluate", {"flag_key": "password", "user_id": "u"}, 200
    )
    assert (evaluation["enabled"], evaluation["value"]) == (True, None)

    # Neither the API nor the database shows them anywhere.
    visible = [
        password.get(path)
        for path in (
            "/flags",
            "/environments/production/flags",
            "/environments/production/configuration",
            "/environments/production/versions/3",
            "/audit-log",
        )
    ]
    # Not even encrypted. Every Fernet token starts like this.
    assert "gAAAA" not in str(visible)
    assert visible[2]["snapshot"]["flags"]["password"]["value"] is None
    with engine.connect() as connection:
        for table in (
            "feature_flags",
            "flag_environment_states",
            "configuration_versions",
            "audit_logs",
            "outbox_events",
        ):
            visible.append(connection.scalars(text(f"SELECT t::text FROM {table} t")).all())  # noqa: S608
    for value in (SECRET, OTHER, "third-value"):
        assert value not in str(visible)
    assert "(hidden)" in str(visible)


def test_unchanged_sensitive_value_creates_no_version(password: Tenant) -> None:
    password.edit(STATE, {"value": SECRET})
    password.edit("/flags/password", {"default_value": SECRET})
    assert password.configuration("production")["version"] == 2


def test_rollback_restores_a_sensitive_value(password: Tenant) -> None:
    password.edit(STATE, {"enabled": True, "value": OTHER})
    password.edit(STATE, {"value": "wrong"})
    result = password.post(
        "/environments/production/rollback", {"version": 3, "expected_version": 4}, 200
    )
    assert result["differences"] == []
    assert sdk_flags(password)["password"]["value"] == OTHER


def test_boolean_flags_cannot_be_sensitive(tenant: Tenant) -> None:
    tenant.post("/flags", {"key": "x", "name": "X", "sensitive": True}, 422)


def with_keys(settings: Settings, tenant: Tenant, *keys: str) -> Tenant:
    changed = settings.model_copy(update={"encryption_keys": SecretStr(",".join(keys))})
    client = TestClient(create_app(changed), headers=dict(tenant.client.headers))
    return Tenant(client, tenant.id, api_keys=tenant.api_keys)


def test_encryption_keys_can_be_rotated(settings: Settings, password: Tenant) -> None:
    old, new = settings.encryption_keys.get_secret_value(), Fernet.generate_key().decode()
    rotated = with_keys(settings, password, new, old)
    assert sdk_flags(rotated)["password"]["value"] == SECRET
    rotated.edit(STATE, {"enabled": True, "value": OTHER})
    assert sdk_flags(rotated)["password"]["value"] == OTHER


def test_missing_encryption_key_is_an_error_not_a_wrong_value(
    settings: Settings, password: Tenant
) -> None:
    for keys in ([], [Fernet.generate_key().decode()]):
        broken = with_keys(settings, password, *keys)
        response = broken.client.get("/api/v1/sdk/configuration", headers=password.sdk_headers())
        assert response.status_code == 503
    body = {"key": f"k{uuid4().hex}", "name": "K", "value_type": "string", "default_value": "x"}
    unavailable = with_keys(settings, password)
    unavailable.post("/flags", {**body, "sensitive": True}, 422)
    unavailable.post("/flags", body)
