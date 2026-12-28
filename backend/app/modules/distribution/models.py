import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, CreatedAtMixin, IdMixin


class OutboxEvent(IdMixin, CreatedAtMixin, Base):
    """Schema only. Phase 4 defines the event format, then writes and publishes events."""

    __tablename__ = "outbox_events"

    environment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("environments.id"))
    event_type: Mapped[str] = mapped_column(String(100))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    published_at: Mapped[datetime | None]
