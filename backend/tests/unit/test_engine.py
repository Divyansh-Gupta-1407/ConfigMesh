import json
from typing import Any

import pytest

from app.core.config import BACKEND_DIR
from app.modules.rollout.engine import User, evaluate

SPEC = json.loads((BACKEND_DIR.parent / "spec/evaluation-cases.json").read_text(encoding="utf-8"))


def snapshot(percentage: int) -> dict[str, Any]:
    flag = {
        "value_type": "boolean",
        "enabled": True,
        "value": True,
        "default_value": False,
        "rollout_percentage": percentage,
        "rules": [],
    }
    return {"schema_version": 2, "flags": {"flag": flag}}


@pytest.mark.parametrize("case", SPEC["cases"], ids=lambda case: case["name"])
def test_matches_shared_cases(case: dict[str, Any]) -> None:
    user = User(id=case["user_id"], attributes=case["attributes"])
    result = evaluate(SPEC["snapshot"], case["flag_key"], user)
    assert {name: getattr(result, name) for name in case["expected"]} == case["expected"]


def test_raising_the_percentage_only_adds_users() -> None:
    users = [User(id=f"user_{number}") for number in range(5_000)]
    previous: set[str | None] = set()
    for percentage in (0, 5, 20, 50, 100):
        current = {
            user.id for user in users if evaluate(snapshot(percentage), "flag", user).enabled
        }
        assert previous <= current
        assert abs(len(current) / len(users) - percentage / 100) < 0.03
        previous = current
    assert len(previous) == len(users)


def test_snapshot_from_before_rollouts_means_everyone() -> None:
    old = snapshot(100)
    old["schema_version"] = 1
    del old["flags"]["flag"]["rollout_percentage"], old["flags"]["flag"]["rules"]
    assert evaluate(old, "flag", User(id="u")).enabled is True
