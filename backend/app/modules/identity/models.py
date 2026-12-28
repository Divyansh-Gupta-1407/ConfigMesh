import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, CreatedAtMixin, IdMixin, TimestampMixin, text_enum


class Role(StrEnum):
    PLATFORM_ADMINISTRATOR = "platform_administrator"
    DEVELOPER = "developer"
    RELEASE_MANAGER = "release_manager"
    VIEWER = "viewer"


class Organization(IdMixin, TimestampMixin, Base):
    """A tenant. All other business data belongs to exactly one organization."""

    __tablename__ = "organizations"

    key: Mapped[str] = mapped_column(String(100), unique=True)
    name: Mapped[str] = mapped_column(String(200))


# The tables below exist so the schema is complete. Phase 6 adds their behaviour.


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True)
    display_name: Mapped[str] = mapped_column(String(200))


class Membership(CreatedAtMixin, Base):
    __tablename__ = "memberships"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True, index=True)
    role: Mapped[Role] = mapped_column(text_enum(Role, "role"))


class ApiKey(IdMixin, CreatedAtMixin, Base):
    """Holds only a hash of the key; the key itself must never be stored."""

    __tablename__ = "api_keys"

    environment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("environments.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    key_prefix: Mapped[str] = mapped_column(String(20))
    key_hash: Mapped[str] = mapped_column(String(255), unique=True)
    revoked_at: Mapped[datetime | None]
