import uuid
from datetime import datetime
from typing import Any

from pydantic import Field, JsonValue

from app.core.schemas import Description, Key, Name, PatchModel, RequestModel, ResponseModel
from app.modules.configuration.models import ChangeType, ValueType


class EnvironmentCreate(RequestModel):
    key: Key
    name: Name


class EnvironmentUpdate(PatchModel):
    name: Name


class EnvironmentRead(ResponseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    key: str
    name: str
    created_at: datetime
    updated_at: datetime


class FlagCreate(RequestModel):
    key: Key
    name: Name
    description: Description = ""
    value_type: ValueType = ValueType.BOOLEAN
    default_value: JsonValue = Field(
        default=None,
        description="Served while the flag is disabled. Required unless the flag is boolean.",
    )


class FlagUpdate(PatchModel):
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
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


class FlagStateUpdate(PatchModel):
    enabled: bool | None = Field(default=None, strict=True)
    value: JsonValue = Field(default=None, description="Served while the flag is enabled.")


class FlagStateRead(ResponseModel):
    flag_key: str
    value_type: ValueType
    enabled: bool
    value: JsonValue
    default_value: JsonValue
    updated_at: datetime


class VersionSummary(ResponseModel):
    version: int
    change_type: ChangeType
    flag_key: str | None
    created_at: datetime


class VersionRead(VersionSummary):
    snapshot: dict[str, Any]
