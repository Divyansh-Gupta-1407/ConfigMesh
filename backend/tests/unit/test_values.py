import math
from typing import Any

import pytest

from app.core.errors import InvalidValueError
from app.core.schemas import MAX_NUMBER
from app.modules.configuration.models import ValueType
from app.modules.configuration.values import (
    MAX_DEPTH,
    MAX_VALUE_BYTES,
    canonical_json,
    validate_default_value,
    validate_enabled_value,
)


def nested(depth: int) -> list[Any]:
    value: list[Any] = []
    for _ in range(depth - 1):
        value = [value]
    return value


@pytest.mark.parametrize(
    ("value_type", "value"),
    [
        (ValueType.BOOLEAN, True),
        (ValueType.STRING, ""),
        (ValueType.STRING, "नमस्ते 🚀"),
        (ValueType.STRING, "a" * (MAX_VALUE_BYTES - 2)),  # Two bytes are the quotes.
        (ValueType.NUMBER, 0),
        (ValueType.NUMBER, 2.5),
        (ValueType.NUMBER, -MAX_NUMBER),
        (ValueType.JSON, {"retries": 3, "hosts": ["a", None, True]}),
        (ValueType.JSON, nested(MAX_DEPTH)),
    ],
)
def test_accepts_valid_values(value_type: ValueType, value: Any) -> None:
    validate_enabled_value(value_type, value)


@pytest.mark.parametrize(
    ("value_type", "value"),
    [
        (ValueType.BOOLEAN, 1),
        (ValueType.BOOLEAN, "true"),
        (ValueType.STRING, 5),
        (ValueType.STRING, "a\x00b"),
        (ValueType.STRING, "\ud800"),
        (ValueType.STRING, "a" * (MAX_VALUE_BYTES - 1)),
        (ValueType.NUMBER, True),
        (ValueType.NUMBER, "5"),
        (ValueType.NUMBER, math.nan),
        (ValueType.NUMBER, math.inf),
        (ValueType.NUMBER, MAX_NUMBER + 1),
        (ValueType.NUMBER, 10**400),  # Too large to convert to a float.
        (ValueType.JSON, "text"),
        (ValueType.JSON, None),
        (ValueType.JSON, {"a": [math.nan]}),
        (ValueType.JSON, {"a\x00": 1}),
        (ValueType.JSON, nested(MAX_DEPTH + 1)),
    ],
)
def test_rejects_invalid_values(value_type: ValueType, value: Any) -> None:
    with pytest.raises(InvalidValueError):
        validate_enabled_value(value_type, value)


def test_boolean_values_are_fixed_so_enabled_is_the_answer() -> None:
    validate_default_value(ValueType.BOOLEAN, False)
    with pytest.raises(InvalidValueError):
        validate_default_value(ValueType.BOOLEAN, True)
    with pytest.raises(InvalidValueError):
        validate_enabled_value(ValueType.BOOLEAN, False)


def test_canonical_json_ignores_key_order_but_not_type() -> None:
    assert canonical_json({"a": 1, "b": 2}) == canonical_json({"b": 2, "a": 1})
    assert canonical_json({"a": 1}) != canonical_json({"a": True})
