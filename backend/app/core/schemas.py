"""Building blocks shared by request and response schemas."""

from typing import Annotated, Self

from fastapi import Path, Query
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

# Beyond this, JavaScript numbers and C++ doubles can no longer hold every integer.
MAX_NUMBER = 2**53 - 1


def reject_nul(value: str) -> str:
    if "\x00" in value:  # PostgreSQL text cannot store it.
        raise ValueError("must not contain NUL characters")
    return value


_KEY_PATTERN = r"^[a-z][a-z0-9_-]*$"
Key = Annotated[str, StringConstraints(pattern=_KEY_PATTERN, max_length=100)]
PathKey = Annotated[str, Path(pattern=_KEY_PATTERN, max_length=100)]
Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
    AfterValidator(reject_nul),
]
Description = Annotated[str, StringConstraints(max_length=2000), AfterValidator(reject_nul)]

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=1_000_000)]


class RequestModel(BaseModel):
    """Rejects unknown fields so that typing mistakes are not silently ignored."""

    model_config = ConfigDict(extra="forbid")


class PatchModel(RequestModel):
    """A partial update: omitted fields stay unchanged, and null is not a value."""

    @model_validator(mode="after")
    def _check_fields(self) -> Self:
        if not self.model_fields_set - {"expected_revision"}:
            raise ValueError("at least one field is required")
        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError(f"{field} must not be null")
        return self


class RevisionedPatchModel(PatchModel):
    """A partial update that is refused if someone else changed the item in between."""

    expected_revision: int = Field(
        ge=1, description="The `revision` of the item when you read it. A newer one gives 409."
    )


class ResponseModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](ResponseModel):
    items: list[T]
    total: int
