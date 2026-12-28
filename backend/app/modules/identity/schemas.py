import uuid
from datetime import datetime

from app.core.schemas import Key, Name, PatchModel, RequestModel, ResponseModel


class OrganizationCreate(RequestModel):
    key: Key
    name: Name


class OrganizationUpdate(PatchModel):
    name: Name


class OrganizationRead(ResponseModel):
    id: uuid.UUID
    key: str
    name: str
    created_at: datetime
    updated_at: datetime
