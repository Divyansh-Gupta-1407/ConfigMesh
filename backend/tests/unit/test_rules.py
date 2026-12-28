import math
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from app.modules.rollout.rules import MAX_CONDITION_DEPTH, MAX_RULES, Operator, Rules
from tests.unit.test_engine import SPEC

adapter: TypeAdapter[Any] = TypeAdapter(Rules)
VALID = {"attribute": "country", "operator": "equals", "value": "IN"}


def rule(condition: Any, **fields: Any) -> dict[str, Any]:
    return {"key": "rule", "condition": condition, "rollout_percentage": 100, **fields}


def comparison(operator: str, value: Any) -> dict[str, Any]:
    return {"attribute": "x", "operator": operator, "value": value}


def nested(depth: int) -> dict[str, Any]:
    condition: dict[str, Any] = VALID
    for _ in range(depth - 1):
        condition = {"all": [condition]}
    return condition


@pytest.mark.parametrize(
    "condition",
    [
        VALID,
        {"all": [VALID, {"any": [VALID, comparison("in", ["a", 1, True, 0.5])]}]},
        comparison("contains", "beta"),
        comparison("less_than", 0.5),
        nested(MAX_CONDITION_DEPTH),
    ],
)
def test_valid_rules_are_stored_unchanged(condition: Any) -> None:
    rules = [rule(condition)]
    stored = [item.model_dump(mode="json") for item in adapter.validate_python(rules)]
    assert repr(stored) == repr(rules)  # repr also distinguishes 1, 1.0 and True.


@pytest.mark.parametrize(
    "condition",
    [
        None,
        {},
        {"all": []},
        {"all": [VALID], "any": [VALID]},
        {"all": VALID},
        {**VALID, "extra": 1},
        {**VALID, "attribute": ""},
        comparison("matches", "x"),
        comparison("equals", ["a"]),
        comparison("equals", None),
        comparison("equals", "a\x00"),
        comparison("equals", math.nan),
        comparison("equals", 2**53),
        comparison("in", "a"),
        comparison("in", []),
        comparison("greater_than", "5"),
        comparison("greater_than", True),
        nested(MAX_CONDITION_DEPTH + 1),
        nested(400),
    ],
)
def test_invalid_conditions_are_rejected(condition: Any) -> None:
    with pytest.raises(ValidationError):
        adapter.validate_python([rule(condition)])


@pytest.mark.parametrize("percentage", [-1, 101, 5.5, "5", True, None])
def test_invalid_percentages_are_rejected(percentage: Any) -> None:
    with pytest.raises(ValidationError):
        adapter.validate_python([rule(VALID, rollout_percentage=percentage)])


def test_rule_keys_must_be_unique() -> None:
    with pytest.raises(ValidationError, match="unique"):
        adapter.validate_python([rule(VALID), rule(VALID)])


def test_rule_count_and_size_are_limited() -> None:
    with pytest.raises(ValidationError):
        adapter.validate_python([rule(VALID, key=f"r{n}") for n in range(MAX_RULES + 1)])
    with pytest.raises(ValidationError, match="bytes"):
        adapter.validate_python([rule(comparison("in", ["x" * 1000] * 70))])


def test_every_operator_is_covered_by_the_shared_cases() -> None:
    used = {
        item["condition"]["operator"]
        for flag in SPEC["snapshot"]["flags"].values()
        for item in flag["rules"]
        if "operator" in item["condition"]
    }
    assert used == set(Operator)
