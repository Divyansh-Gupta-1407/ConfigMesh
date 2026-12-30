"""Creation and retrieval of immutable configuration versions."""

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.database import paginate
from app.core.errors import NotFoundError
from app.modules.configuration.models import (
    ChangeType,
    ConfigurationVersion,
    Environment,
    FeatureFlag,
    FlagEnvironmentState,
)
from app.modules.configuration.values import canonical_json
from app.modules.distribution.outbox import record_configuration_updated

# Lets SDKs detect a snapshot layout they do not understand.
# Version 2 added rollout_percentage and rules.
SNAPSHOT_SCHEMA_VERSION = 2


def publish_version(
    session: Session,
    environment: Environment,
    change_type: ChangeType,
    flag_key: str | None = None,
    restored_version: int | None = None,
) -> None:
    """Save the environment's current state as its next version, with its event.

    Does nothing if the state equals the latest version. The caller must hold the
    organization lock; otherwise two writers could choose the same number.
    """
    session.flush()
    snapshot = _build_snapshot(session, environment.id)
    latest = session.scalar(_versions(environment.id).limit(1))
    if latest is not None and canonical_json(latest.snapshot) == canonical_json(snapshot):
        return
    version = latest.version + 1 if latest is not None else 1
    session.add(
        ConfigurationVersion(
            environment_id=environment.id,
            version=version,
            snapshot=snapshot,
            change_type=change_type,
            flag_key=flag_key,
            restored_version=restored_version,
        )
    )
    record_configuration_updated(
        session,
        organization_id=environment.organization_id,
        environment_id=environment.id,
        environment=environment.key,
        flag_key=flag_key,
        version=version,
    )
    session.flush()


def _build_snapshot(session: Session, environment_id: uuid.UUID) -> dict[str, Any]:
    # Selecting columns, not objects, returns values exactly as PostgreSQL stored them.
    rows = session.execute(
        select(
            FeatureFlag.key,
            FeatureFlag.value_type,
            FeatureFlag.default_value,
            FeatureFlag.sensitive,
            FlagEnvironmentState.enabled,
            FlagEnvironmentState.value,
            FlagEnvironmentState.rollout_percentage,
            FlagEnvironmentState.rules,
        )
        .join(FlagEnvironmentState.flag)
        .where(
            FlagEnvironmentState.environment_id == environment_id,
            FeatureFlag.archived_at.is_(None),
        )
    )
    return {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "flags": {
            row.key: {
                "value_type": row.value_type.value,
                "enabled": row.enabled,
                "value": row.value,
                "default_value": row.default_value,
                "rollout_percentage": row.rollout_percentage,
                "rules": row.rules,
                # Only if true, so that existing snapshots still count as unchanged.
                **({"sensitive": True} if row.sensitive else {}),
            }
            for row in rows
        },
    }


def _versions(environment_id: uuid.UUID) -> Select[ConfigurationVersion]:
    return (
        select(ConfigurationVersion)
        .where(ConfigurationVersion.environment_id == environment_id)
        .order_by(ConfigurationVersion.version.desc())
    )


def get_latest_version(session: Session, environment_id: uuid.UUID) -> ConfigurationVersion:
    # Creating an environment publishes version 1, so there is always a latest version.
    return session.scalars(_versions(environment_id).limit(1)).one()


def get_latest_version_numbers(
    session: Session, environment_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, int]:
    """Return only the numbers, which is much cheaper than loading snapshots."""
    rows = session.execute(
        select(ConfigurationVersion.environment_id, func.max(ConfigurationVersion.version))
        .where(ConfigurationVersion.environment_id.in_(environment_ids))
        .group_by(ConfigurationVersion.environment_id)
    )
    return {environment_id: version for environment_id, version in rows}


def get_version(session: Session, environment_id: uuid.UUID, version: int) -> ConfigurationVersion:
    found = session.get(ConfigurationVersion, (environment_id, version))
    if found is None:
        raise NotFoundError(f"Configuration version {version} not found")
    return found


def list_versions(
    session: Session, environment_id: uuid.UUID, limit: int, offset: int
) -> tuple[Sequence[ConfigurationVersion], int]:
    """Return versions, newest first."""
    return paginate(session, _versions(environment_id), limit, offset)
