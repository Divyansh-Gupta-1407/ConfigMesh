import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Self

from pydantic import Field, JsonValue, field_validator, model_validator

from app.core.schemas import (
    Description,
    Key,
    Name,
    PatchModel,
    RequestModel,
    ResponseModel,
    RevisionedPatchModel,
)
from app.modules.configuration.models import ChangeType, ValueType
from app.modules.configuration.values import hide_sensitive_values
from app.modules.rollout.rules import Percentage, Rule, Rules

PROTECTED = "Whether changes that affect this environment need the release permission."


class EnvironmentCreate(RequestModel):
    key: Key
    name: Name
    protected: bool = Field(default=False, strict=True, description=PROTECTED)


class EnvironmentUpdate(PatchModel):
    name: Name | None = None
    protected: bool | None = Field(default=None, strict=True, description=PROTECTED)


class EnvironmentRead(ResponseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    key: str
    name: str
    protected: bool
    created_at: datetime
    updated_at: datetime


class FlagCreate(RequestModel):
    key: Key
    name: Name
    description: Description = ""
    value_type: ValueType = ValueType.BOOLEAN
    default_value: JsonValue = Field(
        default=None,
        description="Served to users who do not receive the flag. Optional for boolean flags.",
    )
    sensitive: bool = Field(
        default=False,
        strict=True,
        description="Encrypt the values and never show them here; only SDKs receive them. "
        "Cannot be changed later.",
    )


class FlagUpdate(RevisionedPatchModel):
    name: Name | None = None
    description: Description | None = None
    default_value: JsonValue = None


class FlagRead(ResponseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    key: str
    name: str
    description: str
    value_type: ValueType
    default_value: JsonValue
    sensitive: bool
    revision: int
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def _hide_sensitive_value(self) -> Self:
        if self.sensitive:
            self.default_value = None
        return self


class FlagStateUpdate(RevisionedPatchModel):
    enabled: bool | None = Field(default=None, strict=True)
    value: JsonValue = Field(default=None, description="Served to users who receive the flag.")
    rollout_percentage: Percentage | None = Field(
        default=None, description="Share of users who receive the flag if no rule matches."
    )
    rules: Rules | None = Field(
        default=None, description="Checked in order; the first matching rule decides."
    )


class FlagStateRead(ResponseModel):
    flag_key: str
    value_type: ValueType
    enabled: bool
    value: JsonValue
    default_value: JsonValue
    rollout_percentage: int
    rules: list[Rule]
    sensitive: bool
    revision: int
    updated_at: datetime

    @model_validator(mode="after")
    def _hide_sensitive_values(self) -> Self:
        if self.sensitive:
            self.value = self.default_value = None
        return self


class VersionSummary(ResponseModel):
    version: int
    change_type: ChangeType
    flag_key: str | None
    restored_version: int | None
    created_at: datetime


class VersionRead(VersionSummary):
    snapshot: dict[str, Any]

    @field_validator("snapshot")
    @classmethod
    def _hide_sensitive_values(cls, snapshot: dict[str, Any]) -> dict[str, Any]:
        return hide_sensitive_values(snapshot)


VersionNumber = Annotated[int, Field(ge=1, le=2**31 - 1)]


class RollbackRequest(RequestModel):
    version: VersionNumber = Field(description="The version to restore.")
    expected_version: VersionNumber = Field(
        description="The environment's version when you decided. A newer one gives 409."
    )


class DifferenceReason(StrEnum):
    CREATED_LATER = "created_later"
    ARCHIVED = "archived"
    DEFAULT_VALUE_CHANGED = "default_value_changed"


class RollbackDifference(ResponseModel):
    flag_key: str
    reason: DifferenceReason


class RollbackResult(ResponseModel):
    version: int = Field(
        description="The current version: a new one, unless there was nothing to change."
    )
    restored_version: int
    differences: list[RollbackDifference] = Field(
        description="Flags that still differ from the restored version. Those created later "
        "are now disabled. Archived flags and default values belong to all environments, so "
        "a rollback leaves them alone."
    )
