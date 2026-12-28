"""Format and validation of targeting rules."""

from enum import StrEnum
from typing import Annotated, Any, Self

from pydantic import (
    AfterValidator,
    Discriminator,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StringConstraints,
    Tag,
    TypeAdapter,
    model_validator,
)

from app.core.schemas import MAX_NUMBER, Key, RequestModel, reject_nul

MAX_RULES = 50
MAX_RULES_BYTES = 64 * 1024
MAX_CONDITION_DEPTH = 5
# Refers to the user's ID, so rules can target specific users.
USER_ID_ATTRIBUTE = "user_id"


def _check_number(value: float) -> float:
    if not abs(value) <= MAX_NUMBER:  # Also rejects NaN.
        raise ValueError(f"numbers must be within ±{MAX_NUMBER}")
    return value


AttributeName = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_.-]*$", max_length=100)
]
AttributeText = Annotated[
    str, StringConstraints(strict=True, max_length=1000), AfterValidator(reject_nul)
]
Scalar = (
    AttributeText
    | StrictBool
    | Annotated[StrictInt, AfterValidator(_check_number)]
    | Annotated[StrictFloat, AfterValidator(_check_number)]
)
Percentage = Annotated[int, Field(ge=0, le=100, strict=True)]


class Operator(StrEnum):
    EQUALS = "equals"
    NOT_EQUALS = "not_equals"
    IN = "in"
    NOT_IN = "not_in"
    CONTAINS = "contains"
    GREATER_THAN = "greater_than"
    GREATER_THAN_OR_EQUAL = "greater_than_or_equal"
    LESS_THAN = "less_than"
    LESS_THAN_OR_EQUAL = "less_than_or_equal"


LIST_OPERATORS = {Operator.IN, Operator.NOT_IN}
NUMERIC_OPERATORS = {
    Operator.GREATER_THAN,
    Operator.GREATER_THAN_OR_EQUAL,
    Operator.LESS_THAN,
    Operator.LESS_THAN_OR_EQUAL,
}


class Comparison(RequestModel):
    """Compares one user attribute, for example: country equals "IN"."""

    attribute: AttributeName
    operator: Operator
    value: Scalar | Annotated[list[Scalar], Field(min_length=1, max_length=1000)]

    @model_validator(mode="after")
    def _check_value_suits_operator(self) -> Self:
        if self.operator in LIST_OPERATORS:
            if not isinstance(self.value, list):
                raise ValueError(f"'{self.operator}' needs a list of values")
        elif isinstance(self.value, list):
            raise ValueError(f"'{self.operator}' needs a single value")
        elif self.operator in NUMERIC_OPERATORS and isinstance(self.value, bool | str):
            raise ValueError(f"'{self.operator}' needs a number")
        return self


class AllOf(RequestModel):
    """AND: every condition must match."""

    all: Annotated[list[Condition], Field(min_length=1, max_length=50)]


class AnyOf(RequestModel):
    """OR: at least one condition must match."""

    any: Annotated[list[Condition], Field(min_length=1, max_length=50)]


def _condition_kind(value: Any) -> str:
    """Choose the format by its key, which keeps error messages about one format only."""
    for kind in ("all", "any"):
        if kind in value if isinstance(value, dict) else hasattr(value, kind):
            return kind
    return "comparison"


type Condition = Annotated[
    Annotated[AllOf, Tag("all")]
    | Annotated[AnyOf, Tag("any")]
    | Annotated[Comparison, Tag("comparison")],
    Discriminator(_condition_kind),
]


def _depth(condition: AllOf | AnyOf | Comparison) -> int:
    match condition:
        case AllOf():
            return 1 + max(_depth(item) for item in condition.all)
        case AnyOf():
            return 1 + max(_depth(item) for item in condition.any)
        case Comparison():
            return 1


class Rule(RequestModel):
    """Users who match the condition get this rule's percentage."""

    key: Key
    condition: Condition
    rollout_percentage: Percentage = 100

    @model_validator(mode="after")
    def _check_depth(self) -> Self:
        if _depth(self.condition) > MAX_CONDITION_DEPTH:
            raise ValueError(f"conditions must not be nested deeper than {MAX_CONDITION_DEPTH}")
        return self


def _check_rules(rules: list[Rule]) -> list[Rule]:
    if len({rule.key for rule in rules}) != len(rules):
        raise ValueError("rule keys must be unique")
    if len(TypeAdapter(list[Rule]).dump_json(rules)) > MAX_RULES_BYTES:
        raise ValueError(f"rules must not exceed {MAX_RULES_BYTES} bytes")
    return rules


# Checked in order; the first matching rule decides.
Rules = Annotated[list[Rule], Field(max_length=MAX_RULES), AfterValidator(_check_rules)]
