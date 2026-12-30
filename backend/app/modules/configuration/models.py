import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import (
    Base,
    CreatedAtMixin,
    IdMixin,
    RevisionMixin,
    TimestampMixin,
    text_enum,
)


class ValueType(StrEnum):
    BOOLEAN = "boolean"
    STRING = "string"
    NUMBER = "number"
    JSON = "json"


class ChangeType(StrEnum):
    ENVIRONMENT_CREATED = "environment_created"
    FLAG_CREATED = "flag_created"
    FLAG_UPDATED = "flag_updated"
    FLAG_ARCHIVED = "flag_archived"
    ROLLED_BACK = "rolled_back"


class Environment(IdMixin, TimestampMixin, Base):
    __tablename__ = "environments"
    __table_args__ = (
        UniqueConstraint("organization_id", "key"),
        # Target for the composite foreign key in FlagEnvironmentState.
        UniqueConstraint("organization_id", "id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    key: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(200))
    # Changes that affect a protected environment need the release permission.
    protected: Mapped[bool] = mapped_column(server_default=false())


class FeatureFlag(IdMixin, TimestampMixin, RevisionMixin, Base):
    """What a flag is, across all environments of an organization."""

    __tablename__ = "feature_flags"
    __table_args__ = (
        # Includes archived flags, so an old key can never return with a new meaning.
        UniqueConstraint("organization_id", "key"),
        UniqueConstraint("organization_id", "id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"))
    key: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    value_type: Mapped[ValueType] = mapped_column(text_enum(ValueType, "value_type"))
    # Served while the flag is disabled, and to users who do not receive it.
    default_value: Mapped[Any] = mapped_column(JSONB)
    # Values of sensitive flags are stored encrypted, here, in states and in snapshots.
    sensitive: Mapped[bool] = mapped_column(server_default=false())
    archived_at: Mapped[datetime | None]


class FlagEnvironmentState(TimestampMixin, RevisionMixin, Base):
    """How a flag behaves in one environment."""

    __tablename__ = "flag_environment_states"
    __table_args__ = (
        # Both keys include organization_id, so the database itself refuses to
        # connect a flag to another organization's environment.
        ForeignKeyConstraint(
            ["organization_id", "environment_id"],
            ["environments.organization_id", "environments.id"],
        ),
        ForeignKeyConstraint(
            ["organization_id", "flag_id"],
            ["feature_flags.organization_id", "feature_flags.id"],
        ),
        CheckConstraint("rollout_percentage BETWEEN 0 AND 100", name="rollout_percentage_range"),
    )

    environment_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    flag_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    organization_id: Mapped[uuid.UUID]
    enabled: Mapped[bool]
    # Served to users who receive the flag.
    value: Mapped[Any] = mapped_column(JSONB)
    # Applies to users who match no rule.
    rollout_percentage: Mapped[int] = mapped_column(server_default=text("100"))
    # Validated by app.modules.rollout.rules.
    rules: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))

    flag: Mapped[FeatureFlag] = relationship(viewonly=True)


class ConfigurationVersion(CreatedAtMixin, Base):
    """A complete, permanent snapshot of one environment.

    A trigger created in the migration rejects UPDATE, DELETE and TRUNCATE.
    """

    __tablename__ = "configuration_versions"
    __table_args__ = (
        CheckConstraint("version > 0", name="version_positive"),
        CheckConstraint("restored_version < version", name="restored_version_older"),
    )

    environment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("environments.id"), primary_key=True
    )
    version: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    change_type: Mapped[ChangeType] = mapped_column(text_enum(ChangeType, "change_type"))
    flag_key: Mapped[str | None] = mapped_column(String(100))
    # Only for rollbacks: the version whose states were copied.
    restored_version: Mapped[int | None]
