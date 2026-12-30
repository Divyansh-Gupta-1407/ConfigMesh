import uuid
from datetime import datetime
from typing import Any

from app.core.schemas import ResponseModel


class AuditEntryRead(ResponseModel):
    id: uuid.UUID
    created_at: datetime
    organization_id: uuid.UUID | None
    actor_user_id: uuid.UUID | None
    actor_email: str | None
    action: str
    resource_type: str
    resource_id: str
    details: dict[str, Any]
