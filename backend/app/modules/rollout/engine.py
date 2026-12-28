"""Feature evaluation, as specified in docs/architecture/evaluation.md.

Pure functions over a configuration snapshot: no database, network or clock. One
loaded snapshot can answer any number of evaluations.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from app.modules.rollout.hashing import get_bucket
from app.modules.rollout.rules import USER_ID_ATTRIBUTE, Operator


class Reason(StrEnum):
    """The step that decided the result."""

    FLAG_NOT_FOUND = "FLAG_NOT_FOUND"
    FLAG_DISABLED = "FLAG_DISABLED"
    TARGETING_RULE = "TARGETING_RULE"
    PERCENTAGE_ROLLOUT = "PERCENTAGE_ROLLOUT"
    USER_ID_REQUIRED = "USER_ID_REQUIRED"


@dataclass(frozen=True)
class User:
    id: str | None = None
    attributes: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Evaluation:
    enabled: bool
    value: Any
    reason: Reason
    bucket: int | None = None
    rollout_percentage: int | None = None
    rule_key: str | None = None


def evaluate(snapshot: Mapping[str, Any], flag_key: str, user: User) -> Evaluation:
    """Decide whether a user receives a flag, and explain why."""
    flag = snapshot["flags"].get(flag_key)
    if flag is None:
        return Evaluation(enabled=False, value=None, reason=Reason.FLAG_NOT_FOUND)
    if not flag["enabled"]:
        return Evaluation(enabled=False, value=flag["default_value"], reason=Reason.FLAG_DISABLED)

    # Snapshots with schema version 1 have neither rules nor a percentage.
    for rule in flag.get("rules", []):
        if _matches(rule["condition"], user):
            return _roll_out(
                flag_key, flag, user, rule["rollout_percentage"], Reason.TARGETING_RULE, rule["key"]
            )
    return _roll_out(
        flag_key, flag, user, flag.get("rollout_percentage", 100), Reason.PERCENTAGE_ROLLOUT
    )


def _roll_out(
    flag_key: str,
    flag: Mapping[str, Any],
    user: User,
    percentage: int,
    reason: Reason,
    rule_key: str | None = None,
) -> Evaluation:
    bucket = get_bucket(flag_key, user.id) if user.id else None
    if bucket is not None:
        enabled = bucket < percentage
    else:
        # Without a user there is no bucket, but 0% and 100% do not need one.
        enabled = percentage == 100
        if 0 < percentage < 100:
            reason = Reason.USER_ID_REQUIRED
    return Evaluation(
        enabled=enabled,
        value=flag["value"] if enabled else flag["default_value"],
        reason=reason,
        bucket=bucket,
        rollout_percentage=percentage,
        rule_key=rule_key,
    )


def _matches(condition: Mapping[str, Any], user: User) -> bool:
    if "all" in condition:
        return all(_matches(item, user) for item in condition["all"])
    if "any" in condition:
        return any(_matches(item, user) for item in condition["any"])

    name = condition["attribute"]
    actual = (user.id or None) if name == USER_ID_ATTRIBUTE else user.attributes.get(name)
    if actual is None:
        # An unknown attribute matches nothing, not even not_equals or not_in.
        return False
    return _compare(Operator(condition["operator"]), actual, condition["value"])


def _compare(operator: Operator, actual: Any, expected: Any) -> bool:
    match operator:
        case Operator.EQUALS:
            return _equal(actual, expected)
        case Operator.NOT_EQUALS:
            return not _equal(actual, expected)
        case Operator.IN:
            return any(_equal(actual, item) for item in expected)
        case Operator.NOT_IN:
            return not any(_equal(actual, item) for item in expected)
        case Operator.CONTAINS:
            return isinstance(actual, list) and any(_equal(item, expected) for item in actual)

    if not _is_number(actual):
        return False
    match operator:
        case Operator.GREATER_THAN:
            return bool(actual > expected)
        case Operator.GREATER_THAN_OR_EQUAL:
            return bool(actual >= expected)
        case Operator.LESS_THAN:
            return bool(actual < expected)
        case Operator.LESS_THAN_OR_EQUAL:
            return bool(actual <= expected)


def _equal(left: Any, right: Any) -> bool:
    # Python treats True as equal to 1; other languages do not.
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right
    return bool(left == right)


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)
