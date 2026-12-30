"""Who may do what. The expectations are written out, not derived from the code."""

from collections.abc import Callable, Iterator
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.modules.identity.models import Role
from tests.integration.conftest import Tenant, add_user, bearer

PUBLIC = {
    ("GET", "/health"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/password-setup"),
}
SDK = {("GET", "/api/v1/sdk/configuration"), ("GET", "/api/v1/sdk/events")}
ORGANIZATION = "/api/v1/organizations/{organization_id}"


def endpoints(client: TestClient) -> Iterator[tuple[str, str]]:
    """Every operation of the API, from its own description."""
    app = client.app
    assert isinstance(app, FastAPI)
    for path, operations in app.openapi()["paths"].items():
        for method in operations:
            yield method.upper(), path


def fill(path: str, tenant: Tenant) -> str:
    return path.format(
        organization_id=tenant.id,
        environment_key="production",
        flag_key="flag",
        version=1,
        user_id=uuid4(),
        api_key_id=uuid4(),
    )


@pytest.fixture
def prepared(tenant: Tenant) -> Tenant:
    tenant.add_environment("production")
    tenant.add_flag("flag")
    return tenant


def test_every_endpoint_is_protected(
    client: TestClient, settings: Settings, tenant: Tenant
) -> None:
    tenant.add_environment("production")
    outsider = add_user(settings)[1]
    sdk_key = tenant.sdk_headers()
    seen = set()
    for method, path in endpoints(client):
        seen.add((method, path))
        if (method, path) in PUBLIC:
            continue
        url = fill(path, tenant)

        def status(headers: dict[str, str], method: str = method, url: str = url) -> int:
            return client.request(method, url, headers=headers, json={}).status_code

        for wrong in ({"Authorization": ""}, bearer("wrong"), {"Authorization": "Basic YTpi"}):
            assert status(wrong) == 401, (method, path, wrong)
        if (method, path) in SDK:
            assert status(outsider) == 401, f"{path} must not accept a user"
            continue
        assert status(sdk_key) == 401, f"{path} must not accept an API key"
        if path.startswith(ORGANIZATION):
            assert status(outsider) == 404, (method, path)
    assert PUBLIC | SDK <= seen, "the lists above are out of date"


def test_outsiders_cannot_tell_whether_an_organization_exists(
    settings: Settings, prepared: Tenant
) -> None:
    outsider = prepared.acting_as(add_user(settings)[1])
    unknown = Tenant(prepared.client, str(uuid4()), outsider.headers)
    for path in ("", "/flags", "/members", "/environments/production/configuration"):
        assert outsider.get(path, 404) == unknown.get(path, 404)


Action = Callable[[Tenant, int], Any]
STATE = "/environments/{}/flags/flag"


def edit_state(environment: str) -> Action:
    return lambda t, status: t.edit(STATE.format(environment), {"rollout_percentage": 7}, status)


def roll_back(tenant: Tenant, status: int) -> Any:
    current = tenant.configuration("staging")["version"]
    body = {"version": 1, "expected_version": current}
    return tenant.post("/environments/staging/rollback", body, status)


ACTIONS: dict[str, tuple[str, int, Action]] = {
    # name: (roles that may do it, status on success, action)
    "read flags": ("VDRA", 200, lambda t, s: t.get("/flags", s)),
    "read snapshot": (
        "VDRA",
        200,
        lambda t, s: t.get("/environments/production/configuration", s),
    ),
    "evaluate": (
        "VDRA",
        200,
        lambda t, s: t.post("/environments/production/evaluate", {"flag_key": "flag"}, s),
    ),
    "create flag": ("DRA", 201, lambda t, s: t.post("/flags", {"key": "new", "name": "N"}, s)),
    "rename flag": ("DRA", 200, lambda t, s: t.edit("/flags/flag", {"name": "Renamed"}, s)),
    "change unprotected state": ("DRA", 200, edit_state("staging")),
    "change protected state": ("RA", 200, edit_state("production")),
    "change default value": (
        "RA",
        200,
        lambda t, s: t.edit("/flags/limit", {"default_value": 5}, s),
    ),
    "archive flag": ("RA", 204, lambda t, s: t.delete("/flags/flag", s)),
    "roll back": (
        "RA",
        200,
        roll_back,
    ),
    "rename organization": ("A", 200, lambda t, s: t.patch("", {"name": "New"}, s)),
    "create environment": (
        "A",
        201,
        lambda t, s: t.post("/environments", {"key": "qa", "name": "QA"}, s),
    ),
    "remove protection": (
        "A",
        200,
        lambda t, s: t.patch("/environments/production", {"protected": False}, s),
    ),
    "read members": ("A", 200, lambda t, s: t.get("/members", s)),
    "create API key": (
        "A",
        201,
        lambda t, s: t.post("/environments/production/api-keys", {"name": "K"}, s),
    ),
    "read API keys": ("A", 200, lambda t, s: t.get("/environments/production/api-keys", s)),
    "read audit log": ("A", 200, lambda t, s: t.get("/audit-log", s)),
}
ROLES = {
    "V": Role.VIEWER,
    "D": Role.DEVELOPER,
    "R": Role.RELEASE_MANAGER,
    "A": Role.ORGANIZATION_ADMINISTRATOR,
}


@pytest.mark.parametrize("letter", ROLES)
def test_roles(settings: Settings, tenant: Tenant, other_tenant: Tenant, letter: str) -> None:
    tenant.post("/environments", {"key": "production", "name": "P", "protected": True})
    tenant.add_environment("staging")
    tenant.add_flag("flag")
    tenant.add_flag("limit", value_type="number", default_value=1)
    member = tenant.acting_as(add_user(settings, membership=(tenant.id, ROLES[letter]))[1])

    allowed = [name for name, (letters, _, _) in ACTIONS.items() if letter in letters]
    for name in [name for name in ACTIONS if name not in allowed]:
        before = tenant.configuration("production")["version"]
        ACTIONS[name][2](member, 403)
        assert tenant.configuration("production")["version"] == before, name
    # The other way round for permitted actions: later ones must not depend on "archive".
    for name in sorted(allowed, key=lambda name: name in ("archive flag", "remove protection")):
        ACTIONS[name][2](member, ACTIONS[name][1])

    member_elsewhere = other_tenant.acting_as(member.headers or {})
    member_elsewhere.get("/flags", 404)


def test_developers_may_archive_without_protected_environments(
    settings: Settings, prepared: Tenant
) -> None:
    developer = prepared.acting_as(add_user(settings, membership=(prepared.id, Role.DEVELOPER))[1])
    developer.edit("/environments/production/flags/flag", {"enabled": True})
    developer.delete("/flags/flag")


def test_only_platform_administrators_manage_the_platform(
    client: TestClient, settings: Settings, tenant: Tenant
) -> None:
    user, headers = add_user(settings, membership=(tenant.id, Role.ORGANIZATION_ADMINISTRATOR))
    body = {"email": "x@example.com", "display_name": "X"}
    for method, path, json in (
        ("POST", "/organizations", {"key": "mine", "name": "Mine"}),
        ("POST", "/users", body),
        ("GET", "/users", None),
        ("PATCH", f"/users/{user.id}", {"platform_administrator": True}),
        ("POST", f"/users/{user.id}/password-reset", None),
        ("GET", "/audit-log", None),
    ):
        response = client.request(method, f"/api/v1{path}", headers=headers, json=json)
        assert response.status_code == 403, (method, path)

    organizations = client.get("/api/v1/organizations", headers=headers).json()
    assert [item["id"] for item in organizations["items"]] == [tenant.id]
    me = client.get("/api/v1/auth/me", headers=headers).json()
    assert me["user"]["email"] == user.email
    assert me["memberships"][0]["role"] == "organization_administrator"


def test_membership_changes_apply_immediately(settings: Settings, prepared: Tenant) -> None:
    user, headers = add_user(settings)
    member = prepared.acting_as(headers)
    member.get("/flags", 404)
    prepared.post("/members", {"email": user.email.upper(), "role": "viewer"})
    prepared.post("/members", {"email": user.email, "role": "developer"}, 409)
    prepared.post("/members", {"email": "nobody@example.com", "role": "viewer"}, 404)
    prepared.post("/members", {"email": user.email, "role": "platform_administrator"}, 422)
    member.get("/flags")
    member.post("/flags", {"key": "x", "name": "X"}, 403)

    path = f"/members/{user.id}"
    assert prepared.patch(path, {"role": "developer"})["role"] == "developer"
    member.post("/flags", {"key": "x", "name": "X"})
    prepared.delete(path)
    member.get("/flags", 404)
    prepared.delete(path, 404)


def test_members_are_managed_only_inside_the_organization(
    settings: Settings, tenant: Tenant, other_tenant: Tenant
) -> None:
    user, _ = add_user(settings, membership=(other_tenant.id, Role.VIEWER))
    administrator = tenant.acting_as(
        add_user(settings, membership=(tenant.id, Role.ORGANIZATION_ADMINISTRATOR))[1]
    )
    administrator.patch(f"/members/{user.id}", {"role": "developer"}, 404)
    administrator.delete(f"/members/{user.id}", 404)
    assert other_tenant.get("/members")["items"][0]["role"] == "viewer"


# API keys


def test_api_key_reads_only_its_environment(client: TestClient, prepared: Tenant) -> None:
    prepared.add_environment("staging")
    prepared.edit("/environments/production/flags/flag", {"enabled": True})
    for environment, version in (("production", 3), ("staging", 1)):
        response = client.get(
            "/api/v1/sdk/configuration", headers=prepared.sdk_headers(environment)
        )
        assert response.json()["version"] == version


def test_api_key_is_shown_once_and_can_be_revoked(
    client: TestClient, prepared: Tenant, other_tenant: Tenant
) -> None:
    path = "/environments/production/api-keys"
    created = prepared.post(path, {"name": "Orders"})
    key = created.pop("key")
    assert key.startswith(created["key_prefix"] + "_")
    listed = prepared.get(path)
    assert listed["items"] == [created]
    assert key not in str(listed)

    def status() -> int:
        return client.get("/api/v1/sdk/configuration", headers=bearer(key)).status_code

    assert status() == 200
    other_tenant.add_environment("production")
    other_tenant.delete(f"{path}/{created['id']}", 404)
    assert status() == 200, "another organization cannot revoke it"
    prepared.delete(f"{path}/{created['id']}")
    prepared.delete(f"{path}/{created['id']}")
    assert status() == 401
    assert prepared.get(path)["items"][0]["revoked_at"] is not None
