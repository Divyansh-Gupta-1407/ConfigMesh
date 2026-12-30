import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, CreatedAtMixin, IdMixin


class OutboxEvent(IdMixin, CreatedAtMixin, Base):
    """An event that is saved with the change it describes. See outbox.py."""

    __tablename__ = "outbox_events"
    __table_args__ = (
        # Contains only waiting events, so finding them stays fast as the table grows.
        Index("ix_outbox_events_pending", "id", postgresql_where=text("published_at IS NULL")),
    )

    environment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("environments.id"))
    event_type: Mapped[str] = mapped_column(String(100))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    published_at: Mapped[datetime | None]
