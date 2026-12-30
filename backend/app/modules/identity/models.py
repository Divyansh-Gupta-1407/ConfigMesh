import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import ForeignKey, String, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, CreatedAtMixin, IdMixin, TimestampMixin, text_enum


class Role(StrEnum):
    """A member's role in one organization. See access.py for what each may do.

    Platform administrators are not listed: theirs is a property of the user.
    """

    VIEWER = "viewer"
    DEVELOPER = "developer"
    RELEASE_MANAGER = "release_manager"
    ORGANIZATION_ADMINISTRATOR = "organization_administrator"


class Organization(IdMixin, TimestampMixin, Base):
    """A tenant. All other business data belongs to exactly one organization."""

    __tablename__ = "organizations"

    key: Mapped[str] = mapped_column(String(100), unique=True)
    name: Mapped[str] = mapped_column(String(200))


class User(IdMixin, TimestampMixin, Base):
    """A person. Users are disabled, never deleted, because the audit log names them."""

    __tablename__ = "users"

    # Always lowercase; see app.modules.identity.schemas.Email.
    email: Mapped[str] = mapped_column(String(320), unique=True)
    display_name: Mapped[str] = mapped_column(String(200))
    # May do everything in every organization.
    platform_administrator: Mapped[bool] = mapped_column(server_default=false())
    # Empty until the user has chosen a password.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    # A one-time token with which the user chooses a password.
    setup_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    setup_token_expires_at: Mapped[datetime | None]
    disabled_at: Mapped[datetime | None]


class UserSession(IdMixin, CreatedAtMixin, Base):
    """A login. Deleting the row ends it immediately."""

    __tablename__ = "user_sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]

    user: Mapped[User] = relationship(viewonly=True, lazy="joined")


class Membership(CreatedAtMixin, Base):
    __tablename__ = "memberships"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True, index=True)
    role: Mapped[Role] = mapped_column(text_enum(Role, "role"))

    user: Mapped[User] = relationship(viewonly=True)


class ApiKey(IdMixin, CreatedAtMixin, Base):
    """Lets SDKs read one environment. The key itself is never stored."""

    __tablename__ = "api_keys"

    environment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("environments.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    # The public first part, by which people recognize a key.
    key_prefix: Mapped[str] = mapped_column(String(20))
    key_hash: Mapped[str] = mapped_column(String(255), unique=True)
    revoked_at: Mapped[datetime | None]
