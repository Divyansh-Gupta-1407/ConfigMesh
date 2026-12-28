from typing import Any

import pytest
from sqlalchemy import Engine, event

from app.modules.rollout import engine as rollout_engine
from tests.integration.conftest import Tenant

STATE = "/environments/production/flags/new_payment_gateway"
BETA = {
    "key": "beta-testers",
    "condition": {"attribute": "groups", "operator": "contains", "value": "beta"},
    "rollout_percentage": 100,
}


@pytest.fixture
def tenant(tenant: Tenant) -> Tenant:
    tenant.add_environment("staging")
    tenant.add_environment("production")
    tenant.add_flag("new_payment_gateway")
    return tenant


def evaluate(
    tenant: Tenant, user_id: str | None = "user_123", environment: str = "production", **extra: Any
) -> Any:
    body = {"flag_key": "new_payment_gateway", "user_id": user_id, **extra}
    return tenant.post(f"/environments/{environment}/evaluate", body, status=200)


def test_rollout_from_zero_to_everyone_and_back(tenant: Tenant) -> None:
    """user_123 has bucket 30 for this flag; see spec/hash-vectors.json."""
    results = []
    for percentage in (0, 30, 31, 100, 0):
        tenant.patch(STATE, {"enabled": True, "rollout_percentage": percentage})
        results.append(evaluate(tenant)["enabled"])
    assert results == [False, False, True, True, False]
    assert evaluate(tenant) == {
        "flag_key": "new_payment_gateway",
        "enabled": False,
        "value": False,
        "reason": "PERCENTAGE_ROLLOUT",
        "bucket": 30,
        "rollout_percentage": 0,
        "rule_key": None,
        "config_version": 7,
    }


def test_environments_are_evaluated_separately(tenant: Tenant) -> None:
    tenant.patch("/environments/staging/flags/new_payment_gateway", {"enabled": True})
    assert evaluate(tenant, environment="staging")["enabled"] is True
    result = evaluate(tenant, environment="production")
    assert (result["enabled"], result["reason"]) == (False, "FLAG_DISABLED")


def test_rules_are_saved_versioned_and_applied(tenant: Tenant) -> None:
    updated = tenant.patch(STATE, {"enabled": True, "rollout_percentage": 0, "rules": [BETA]})
    assert updated["rules"] == [BETA]
    assert tenant.get(STATE) == updated
    configuration = tenant.configuration("production")
    assert configuration["snapshot"]["schema_version"] == 2
    assert configuration["snapshot"]["flags"]["new_payment_gateway"]["rules"] == [BETA]

    beta = evaluate(tenant, attributes={"groups": ["beta"]})
    assert (beta["enabled"], beta["reason"], beta["rule_key"]) == (
        True,
        "TARGETING_RULE",
        "beta-testers",
    )
    assert evaluate(tenant)["enabled"] is False

    tenant.patch(STATE, {"rules": [BETA]})  # Unchanged, so no new version.
    assert tenant.configuration("production")["version"] == configuration["version"]
    assert tenant.patch(STATE, {"rules": []})["rules"] == []


def test_rule_value_change_from_one_to_true_is_saved(tenant: Tenant) -> None:
    def rules(value: Any) -> dict[str, Any]:
        condition = {"attribute": "beta", "operator": "equals", "value": value}
        return {"rules": [{**BETA, "condition": condition}]}

    tenant.patch(STATE, rules(1))
    assert tenant.patch(STATE, rules(True))["rules"][0]["condition"]["value"] is True


def test_missing_user_and_unknown_or_archived_flag(tenant: Tenant) -> None:
    tenant.patch(STATE, {"enabled": True, "rollout_percentage": 50})
    assert evaluate(tenant, user_id=None)["reason"] == "USER_ID_REQUIRED"
    assert evaluate(tenant, flag_key="unknown")["reason"] == "FLAG_NOT_FOUND"
    tenant.delete("/flags/new_payment_gateway")
    assert evaluate(tenant)["reason"] == "FLAG_NOT_FOUND"


@pytest.mark.parametrize(
    "body",
    [
        {"rollout_percentage": 101},
        {"rollout_percentage": None},
        {"rules": [{**BETA, "key": "Not Valid"}]},
        {"rules": [BETA, BETA]},
        {"enabled": True, "rules": [{"key": "x"}]},
    ],
)
def test_invalid_rollout_changes_nothing(tenant: Tenant, body: dict[str, Any]) -> None:
    before = tenant.get(STATE)
    tenant.patch(STATE, body, 422)
    assert tenant.get(STATE) == before


@pytest.mark.parametrize(
    "extra",
    [
        {"attributes": {"user_id": "x"}},
        {"attributes": {"x": {"nested": 1}}},
        {"attributes": {"x": None}},
        {"user_id": 5},
        {"flag_key": "Not Valid"},
    ],
)
def test_invalid_evaluation_request(tenant: Tenant, extra: dict[str, Any]) -> None:
    body = {"flag_key": "new_payment_gateway", **extra}
    tenant.post("/environments/production/evaluate", body, 422)


def test_evaluation_respects_organizations(tenant: Tenant, other_tenant: Tenant) -> None:
    other_tenant.post("/environments/production/evaluate", {"flag_key": "new_payment_gateway"}, 404)
    other_tenant.add_environment("production")
    assert evaluate(other_tenant)["reason"] == "FLAG_NOT_FOUND"


def test_one_loaded_snapshot_answers_many_evaluations_without_queries(tenant: Tenant) -> None:
    tenant.patch(STATE, {"enabled": True, "rollout_percentage": 31})
    snapshot = tenant.configuration("production")["snapshot"]

    queries: list[str] = []

    def record(*args: Any) -> None:
        queries.append(args[2])

    event.listen(Engine, "before_cursor_execute", record)
    try:
        for number in range(1000):
            user = rollout_engine.User(id=f"user_{number}")
            rollout_engine.evaluate(snapshot, "new_payment_gateway", user)
        assert queries == []
        assert evaluate(tenant)["enabled"] is True  # Proves the listener records queries.
        assert queries != []
    finally:
        event.remove(Engine, "before_cursor_execute", record)
