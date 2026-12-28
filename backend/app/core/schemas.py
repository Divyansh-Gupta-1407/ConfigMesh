"""Building blocks shared by request and response schemas."""

from typing import Annotated, Self

from fastapi import Query
from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints, model_validator


def _reject_nul(value: str) -> str:
    if "\x00" in value:  # PostgreSQL text cannot store it.
        raise ValueError("must not contain NUL characters")
    return value


Key = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]*$", max_length=100)]
Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
    AfterValidator(_reject_nul),
]
Description = Annotated[str, StringConstraints(max_length=2000), AfterValidator(_reject_nul)]

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=1_000_000)]


class RequestModel(BaseModel):
    """Rejects unknown fields so that typing mistakes are not silently ignored."""

    model_config = ConfigDict(extra="forbid")


class PatchModel(RequestModel):
    """A partial update: omitted fields stay unchanged, and null is not a value."""

    @model_validator(mode="after")
    def _check_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError(f"{field} must not be null")
        return self


class ResponseModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](ResponseModel):
    items: list[T]
    total: int
