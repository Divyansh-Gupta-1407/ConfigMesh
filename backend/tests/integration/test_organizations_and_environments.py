from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.integration.conftest import Tenant

ORGANIZATIONS = "/api/v1/organizations"


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_organization_lifecycle(client: TestClient, tenant: Tenant) -> None:
    created = tenant.get("")
    updated = tenant.patch("", {"name": "  Renamed  "})
    assert updated["name"] == "Renamed"
    assert updated["key"] == created["key"]
    assert updated["updated_at"] > created["updated_at"]
    assert tenant.get("") == updated

    page = client.get(ORGANIZATIONS, params={"limit": 1}).json()
    assert len(page["items"]) == 1
    assert page["total"] >= 1


def test_duplicate_organization_key_conflicts(client: TestClient, tenant: Tenant) -> None:
    body = {"key": tenant.get("")["key"], "name": "Copy"}
    assert client.post(ORGANIZATIONS, json=body).status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {"key": "valid"},
        {"key": "Upper", "name": "x"},
        {"key": "1st", "name": "x"},
        {"key": "new\n", "name": "x"},
        {"key": "a" * 101, "name": "x"},
        {"key": "valid", "name": "   "},
        {"key": "valid", "name": "a\x00b"},
        {"key": "valid", "name": "x", "unknown": 1},
    ],
)
def test_invalid_organization_is_rejected(client: TestClient, body: dict[str, Any]) -> None:
    assert client.post(ORGANIZATIONS, json=body).status_code == 422


@pytest.mark.parametrize("body", [{}, {"name": None}, {"key": "new-key"}])
def test_invalid_patch_is_rejected(tenant: Tenant, body: dict[str, Any]) -> None:
    tenant.patch("", body, status=422)


def test_unknown_organization_is_not_found(client: TestClient) -> None:
    unknown = Tenant(client, "00000000-0000-0000-0000-000000000000")
    unknown.get("", 404)
    unknown.get("/environments", 404)
    unknown.get("/flags", 404)
    unknown.post("/environments", {"key": "dev", "name": "Dev"}, 404)
    unknown.post("/flags", {"key": "flag", "name": "Flag"}, 404)


def test_environment_lifecycle(tenant: Tenant) -> None:
    for key in ("staging", "development"):
        tenant.add_environment(key)
    page = tenant.get("/environments")
    assert [item["key"] for item in page["items"]] == ["development", "staging"]
    assert page["total"] == 2

    assert tenant.patch("/environments/staging", {"name": "Pre-prod"})["name"] == "Pre-prod"
    assert tenant.get("/environments/staging")["name"] == "Pre-prod"
    tenant.post("/environments", {"key": "staging", "name": "Again"}, 409)
    tenant.get("/environments/missing", 404)


def test_new_environment_starts_at_version_one_with_existing_flags_disabled(
    tenant: Tenant,
) -> None:
    tenant.add_flag("active")
    tenant.add_flag("old")
    tenant.delete("/flags/old")
    tenant.add_environment("production")

    configuration = tenant.configuration("production")
    assert configuration["version"] == 1
    assert configuration["change_type"] == "environment_created"
    assert configuration["snapshot"] == {
        "schema_version": 2,
        "flags": {
            "active": {
                "value_type": "boolean",
                "enabled": False,
                "value": True,
                "default_value": False,
                "rollout_percentage": 100,
                "rules": [],
            }
        },
    }


def test_organizations_are_isolated(tenant: Tenant, other_tenant: Tenant) -> None:
    for each in (tenant, other_tenant):
        each.add_environment("production")
    tenant.add_flag("secret-flag")

    assert other_tenant.get("/flags")["items"] == []
    other_tenant.get("/flags/secret-flag", 404)
    other_tenant.patch("/flags/secret-flag", {"name": "x"}, 404)
    other_tenant.patch("/environments/production/flags/secret-flag", {"enabled": True}, 404)
    other_tenant.delete("/flags/secret-flag", 404)
    assert other_tenant.configuration("production")["version"] == 1

    other_tenant.add_flag("secret-flag")  # Keys are unique only within an organization.
