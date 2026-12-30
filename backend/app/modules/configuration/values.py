"""Validation of flag values. Pure functions with no database access.

The rules accept only what PostgreSQL, Python, C++ and JavaScript all represent
identically, because each of them will read these values.
"""

import json
from collections.abc import Callable
from typing import Any

from app.core.errors import InvalidValueError
from app.core.schemas import MAX_NUMBER
from app.core.secrets import ValueCipher
from app.modules.configuration.models import ValueType

MAX_VALUE_BYTES = 32 * 1024
MAX_DEPTH = 20


def canonical_json(value: Any) -> str:
    """Return one fixed text per value.

    Use this to compare values: Python's == treats True and 1 as equal.
    """
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def validate_default_value(value_type: ValueType, value: Any) -> None:
    """Check the value served while a flag is disabled."""
    _validate(value_type, value, "default_value")
    if value_type is ValueType.BOOLEAN and value is not False:
        raise InvalidValueError("default_value", "a boolean flag is always false when disabled")


def validate_enabled_value(value_type: ValueType, value: Any) -> None:
    """Check the value served while a flag is enabled."""
    _validate(value_type, value, "value")
    if value_type is ValueType.BOOLEAN and value is not True:
        raise InvalidValueError(
            "value", "a boolean flag is always true when enabled; change 'enabled' instead"
        )


def _validate(value_type: ValueType, value: Any, field: str) -> None:
    match value_type:
        case ValueType.BOOLEAN:
            matches = isinstance(value, bool)
        case ValueType.STRING:
            matches = isinstance(value, str)
        case ValueType.NUMBER:
            # bool is a subclass of int in Python.
            matches = isinstance(value, int | float) and not isinstance(value, bool)
        case ValueType.JSON:
            matches = isinstance(value, dict | list)
    if not matches:
        expected = "a JSON object or array" if value_type is ValueType.JSON else f"a {value_type}"
        raise InvalidValueError(field, f"must be {expected}")

    _check_portable(value, field, depth=1)
    if len(canonical_json(value).encode()) > MAX_VALUE_BYTES:
        raise InvalidValueError(field, f"must not exceed {MAX_VALUE_BYTES} bytes")


def _check_portable(value: Any, field: str, depth: int) -> None:
    if depth > MAX_DEPTH:
        raise InvalidValueError(field, f"must not be nested deeper than {MAX_DEPTH} levels")
    match value:
        case str():
            # Lone surrogates are valid in Python strings but not in UTF-8.
            if any(char == "\x00" or "\ud800" <= char <= "\udfff" for char in value):
                raise InvalidValueError(field, "contains characters that cannot be stored")
        case float() | int() if not isinstance(value, bool):
            # Written this way round so that NaN, which is never <= anything, is rejected.
            if not abs(value) <= MAX_NUMBER:
                raise InvalidValueError(field, f"numbers must be within ±{MAX_NUMBER}")
        case dict():
            for key, item in value.items():
                _check_portable(key, field, depth)
                _check_portable(item, field, depth + 1)
        case list():
            for item in value:
                _check_portable(item, field, depth + 1)


def hide_sensitive_values(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Return a snapshot for people: sensitive values are null."""
    return _replace_sensitive_values(snapshot, lambda _: None)


def reveal_sensitive_values(snapshot: dict[str, Any], cipher: ValueCipher) -> dict[str, Any]:
    """Return a snapshot for SDKs: sensitive values are decrypted like any other value."""
    revealed = _replace_sensitive_values(snapshot, cipher.decrypt)
    for flag in revealed["flags"].values():
        flag.pop("sensitive", None)  # SDKs do not need to know.
    return revealed


def _replace_sensitive_values(
    snapshot: dict[str, Any], replace: Callable[[Any], Any]
) -> dict[str, Any]:
    flags = {
        key: {
            **flag,
            "value": replace(flag["value"]),
            "default_value": replace(flag["default_value"]),
        }
        if flag.get("sensitive")
        else dict(flag)
        for key, flag in snapshot["flags"].items()
    }
    return {**snapshot, "flags": flags}
