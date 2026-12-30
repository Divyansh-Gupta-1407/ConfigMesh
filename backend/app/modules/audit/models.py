import uuid
from typing import Any

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, CreatedAtMixin, IdMixin
from app.modules.identity.models import User


class AuditLog(IdMixin, CreatedAtMixin, Base):
    """Who did what. A trigger created in the migration makes entries permanent."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index(None, "organization_id", "created_at"),)

    # Empty for actions outside any organization, such as creating a user.
    organization_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organizations.id"))
    # Empty for actions on the server's command line.
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(100))
    resource_type: Mapped[str] = mapped_column(String(100))
    resource_id: Mapped[str] = mapped_column(String(200))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB)

    actor: Mapped[User | None] = relationship(viewonly=True)

    @property
    def actor_email(self) -> str | None:
        return self.actor.email if self.actor else None
