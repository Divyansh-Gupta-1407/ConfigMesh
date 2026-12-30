"""Rules for environments, feature flags and their per-environment state.

Every function that can change a snapshot follows the same steps: lock the
organization, read, change, then publish a version for each affected environment.
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.orm.attributes import flag_modified

from app.core.database import flush_or_conflict, paginate
from app.core.errors import ConflictError, InvalidValueError, NotFoundError
from app.core.secrets import ValueCipher
from app.modules.audit import service as audit
from app.modules.configuration.models import (
    ChangeType,
    Environment,
    FeatureFlag,
    FlagEnvironmentState,
    ValueType,
)
from app.modules.configuration.schemas import (
    DifferenceReason,
    EnvironmentCreate,
    EnvironmentUpdate,
    FlagCreate,
    FlagStateUpdate,
    FlagUpdate,
    RollbackDifference,
    RollbackRequest,
    RollbackResult,
)
from app.modules.configuration.values import (
    canonical_json,
    validate_default_value,
    validate_enabled_value,
)
from app.modules.configuration.versions import (
    get_latest_version_numbers,
    get_version,
    publish_version,
)
from app.modules.identity.access import Access, Permission
from app.modules.identity.service import get_organization, lock_organization

# Environments


def create_environment(session: Session, access: Access, data: EnvironmentCreate) -> Environment:
    lock_organization(session, access.organization_id)
    environment = Environment(
        organization_id=access.organization_id,
        key=data.key,
        name=data.name,
        protected=data.protected,
    )
    session.add(environment)
    flush_or_conflict(session, f"Environment '{data.key}' already exists")

    # Include archived flags so that every flag has a state in every environment.
    for flag in session.scalars(
        select(FeatureFlag).where(FeatureFlag.organization_id == access.organization_id)
    ):
        session.add(_initial_state(flag, environment))
    publish_version(session, environment, ChangeType.ENVIRONMENT_CREATED)
    audit.record_change(
        session,
        access,
        "environment.created",
        "environment",
        environment.key,
        {"name": environment.name, "protected": environment.protected},
    )
    return environment


def list_environments(
    session: Session, organization_id: uuid.UUID, limit: int, offset: int
) -> tuple[Sequence[Environment], int]:
    get_organization(session, organization_id)
    return paginate(
        session,
        select(Environment)
        .where(Environment.organization_id == organization_id)
        .order_by(Environment.key),
        limit,
        offset,
    )


def get_environment(session: Session, organization_id: uuid.UUID, key: str) -> Environment:
    get_organization(session, organization_id)
    environment = session.scalar(
        select(Environment).where(
            Environment.organization_id == organization_id, Environment.key == key
        )
    )
    if environment is None:
        raise NotFoundError("Environment not found")
    return environment


def update_environment(
    session: Session, access: Access, key: str, data: EnvironmentUpdate
) -> Environment:
    # The lock makes a change that depends on the protection wait for this one.
    lock_organization(session, access.organization_id)
    environment = get_environment(session, access.organization_id, key)
    before = _values(environment, "name", "protected")
    if data.name is not None:
        environment.name = data.name
    if data.protected is not None:
        environment.protected = data.protected
    changes = audit.changes(before, _values(environment, "name", "protected"))
    if changes:
        audit.record_change(
            session,
            access,
            "environment.updated",
            "environment",
            environment.key,
            {"changes": changes},
        )
    session.flush()
    return environment


# Feature flags


def create_flag(
    session: Session, access: Access, data: FlagCreate, cipher: ValueCipher
) -> FeatureFlag:
    default_value = data.default_value
    if "default_value" not in data.model_fields_set:
        if data.value_type is not ValueType.BOOLEAN:
            raise InvalidValueError(
                "default_value", f"is required for a flag of type '{data.value_type}'"
            )
        default_value = False
    validate_default_value(data.value_type, default_value)
    if data.sensitive:
        if data.value_type is ValueType.BOOLEAN:
            raise InvalidValueError("sensitive", "is not possible for boolean flags")
        if not cipher.is_available:
            raise InvalidValueError(
                "sensitive", "needs CONFIGMESH_ENCRYPTION_KEYS to be set on the server"
            )
        default_value = cipher.encrypt(default_value)

    lock_organization(session, access.organization_id)
    flag = FeatureFlag(
        organization_id=access.organization_id,
        key=data.key,
        name=data.name,
        description=data.description,
        value_type=data.value_type,
        default_value=default_value,
        sensitive=data.sensitive,
    )
    session.add(flag)
    flush_or_conflict(session, f"Flag '{data.key}' already exists, or was archived")

    for environment in _all_environments(session, access.organization_id):
        session.add(_initial_state(flag, environment))
        publish_version(session, environment, ChangeType.FLAG_CREATED, flag.key)
    audit.record_change(
        session,
        access,
        "flag.created",
        "flag",
        flag.key,
        {
            "name": flag.name,
            "value_type": flag.value_type,
            "sensitive": flag.sensitive,
            "default_value": audit.HIDDEN if flag.sensitive else flag.default_value,
        },
    )
    return flag


def list_flags(
    session: Session, organization_id: uuid.UUID, include_archived: bool, limit: int, offset: int
) -> tuple[Sequence[FeatureFlag], int]:
    get_organization(session, organization_id)
    statement = (
        select(FeatureFlag)
        .where(FeatureFlag.organization_id == organization_id)
        .order_by(FeatureFlag.key)
    )
    if not include_archived:
        statement = statement.where(FeatureFlag.archived_at.is_(None))
    return paginate(session, statement, limit, offset)


def get_flag(session: Session, organization_id: uuid.UUID, key: str) -> FeatureFlag:
    """Return a flag, including an archived one."""
    get_organization(session, organization_id)
    flag = session.scalar(
        select(FeatureFlag).where(
            FeatureFlag.organization_id == organization_id, FeatureFlag.key == key
        )
    )
    if flag is None:
        raise NotFoundError("Flag not found")
    return flag


def update_flag(
    session: Session, access: Access, key: str, data: FlagUpdate, cipher: ValueCipher
) -> FeatureFlag:
    lock_organization(session, access.organization_id)
    flag = _get_active_flag(session, access.organization_id, key)
    _check_revision(flag, data.expected_revision)
    environments = _all_environments(session, access.organization_id)
    before = _values(flag, *FLAG_FIELDS)
    if data.name is not None:
        flag.name = data.name
    if data.description is not None:
        flag.description = data.description
    if data.default_value is not None:
        validate_default_value(flag.value_type, data.default_value)
        _require_release_if_protected(access, environments)
        _set_value(flag, "default_value", data.default_value, flag.sensitive, cipher)
    changes = _changes(flag, before, _values(flag, *FLAG_FIELDS))
    if changes:
        audit.record_change(session, access, "flag.updated", "flag", flag.key, {"changes": changes})
    session.flush()

    # Creates no version when only the name or description changed.
    for environment in environments:
        publish_version(session, environment, ChangeType.FLAG_UPDATED, flag.key)
    return flag


def archive_flag(session: Session, access: Access, key: str) -> None:
    """Remove a flag from future snapshots but keep it and its history."""
    lock_organization(session, access.organization_id)
    flag = get_flag(session, access.organization_id, key)
    if flag.archived_at is not None:
        return
    environments = _all_environments(session, access.organization_id)
    _require_release_if_protected(access, environments)
    flag.archived_at = datetime.now(UTC)
    for environment in environments:
        publish_version(session, environment, ChangeType.FLAG_ARCHIVED, flag.key)
    audit.record_change(session, access, "flag.archived", "flag", flag.key)


# Flag state in one environment


def list_flag_states(
    session: Session, organization_id: uuid.UUID, environment_key: str, limit: int, offset: int
) -> tuple[Sequence[FlagEnvironmentState], int]:
    environment = get_environment(session, organization_id, environment_key)
    return paginate(
        session,
        select(FlagEnvironmentState)
        .join(FlagEnvironmentState.flag)
        .options(joinedload(FlagEnvironmentState.flag))
        .where(
            FlagEnvironmentState.environment_id == environment.id,
            FeatureFlag.archived_at.is_(None),
        )
        .order_by(FeatureFlag.key),
        limit,
        offset,
    )


def get_flag_state(
    session: Session, organization_id: uuid.UUID, environment_key: str, flag_key: str
) -> FlagEnvironmentState:
    environment = get_environment(session, organization_id, environment_key)
    flag = _get_active_flag(session, organization_id, flag_key)
    return session.get_one(FlagEnvironmentState, (environment.id, flag.id))


def update_flag_state(
    session: Session,
    access: Access,
    environment_key: str,
    flag_key: str,
    data: FlagStateUpdate,
    cipher: ValueCipher,
) -> FlagEnvironmentState:
    lock_organization(session, access.organization_id)
    environment = get_environment(session, access.organization_id, environment_key)
    state = get_flag_state(session, access.organization_id, environment_key, flag_key)
    _require_release_if_protected(access, [environment])
    _check_revision(state, data.expected_revision)
    before = _values(state, *STATE_FIELDS)
    if data.enabled is not None:
        state.enabled = data.enabled
    if data.value is not None:
        validate_enabled_value(state.flag.value_type, data.value)
        _set_value(state, "value", data.value, state.flag.sensitive, cipher)
    if data.rollout_percentage is not None:
        state.rollout_percentage = data.rollout_percentage
    if data.rules is not None:
        _set_json(state, "rules", [rule.model_dump(mode="json") for rule in data.rules])
    changes = _changes(state.flag, before, _values(state, *STATE_FIELDS))
    if changes:
        audit.record_change(
            session,
            access,
            "flag_state.updated",
            "flag_state",
            f"{environment.key}/{flag_key}",
            {"changes": changes},
        )
    publish_version(session, environment, ChangeType.FLAG_UPDATED, flag_key)
    return state


# Rollback


def roll_back(
    session: Session,
    access: Access,
    environment_key: str,
    data: RollbackRequest,
    cipher: ValueCipher,
) -> RollbackResult:
    """Copy the flag states of an earlier version into a new version.

    Changes only this environment. Default values and archiving affect all environments,
    so differences there are reported instead.
    """
    lock_organization(session, access.organization_id)
    environment = get_environment(session, access.organization_id, environment_key)
    current = _current_version(session, environment)
    if current != data.expected_version:
        raise ConflictError(
            f"The environment is now at version {current}. Check the change and try again."
        )
    saved_flags = get_version(session, environment.id, data.version).snapshot["flags"]

    differences: list[RollbackDifference] = []

    def report(flag: FeatureFlag, reason: DifferenceReason) -> None:
        differences.append(RollbackDifference(flag_key=flag.key, reason=reason))

    for state in session.scalars(
        select(FlagEnvironmentState)
        .join(FlagEnvironmentState.flag)
        .options(joinedload(FlagEnvironmentState.flag))
        .where(FlagEnvironmentState.environment_id == environment.id)
        .order_by(FeatureFlag.key)
    ):
        flag = state.flag
        saved = saved_flags.get(flag.key)
        if flag.archived_at is not None:
            if saved is not None:
                report(flag, DifferenceReason.ARCHIVED)
            continue
        if saved is None:
            # The flag did not exist, so nobody received it. Disabling it has that effect.
            state.enabled = False
            report(flag, DifferenceReason.CREATED_LATER)
            continue
        state.enabled = saved["enabled"]
        _set_json(state, "value", saved["value"])
        # Snapshots of schema version 1 have no percentage or rules.
        state.rollout_percentage = saved.get("rollout_percentage", 100)
        _set_json(state, "rules", saved.get("rules", []))
        if _plain_json(saved["default_value"], flag.sensitive, cipher) != _plain_json(
            flag.default_value, flag.sensitive, cipher
        ):
            report(flag, DifferenceReason.DEFAULT_VALUE_CHANGED)

    publish_version(session, environment, ChangeType.ROLLED_BACK, restored_version=data.version)
    version = _current_version(session, environment)
    if version != current:
        audit.record_change(
            session,
            access,
            "environment.rolled_back",
            "environment",
            environment.key,
            {"restored_version": data.version, "version": version},
        )
    return RollbackResult(
        version=version,
        restored_version=data.version,
        differences=differences,
    )


# Helpers

FLAG_FIELDS = ("name", "description", "default_value")
STATE_FIELDS = ("enabled", "value", "rollout_percentage", "rules")


def _values(item: Environment | FeatureFlag | FlagEnvironmentState, *fields: str) -> dict[str, Any]:
    return {field: getattr(item, field) for field in fields}


def _changes(flag: FeatureFlag, before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    hidden = ("value", "default_value") if flag.sensitive else ()
    return audit.changes(before, after, hidden)


def _require_release_if_protected(access: Access, environments: Sequence[Environment]) -> None:
    """Requires the organization lock, so that the protection cannot change meanwhile."""
    if any(environment.protected for environment in environments):
        access.require(Permission.RELEASE)


def _plain_json(stored: Any, sensitive: bool, cipher: ValueCipher) -> str:
    return canonical_json(cipher.decrypt(stored) if sensitive else stored)


def _set_value(
    target: FeatureFlag | FlagEnvironmentState,
    field: str,
    value: Any,
    sensitive: bool,
    cipher: ValueCipher,
) -> None:
    """Assign a flag value, encrypted if it is sensitive.

    Encrypting the same value twice gives different results, so compare the plain ones.
    Otherwise saving without a change would create a version.
    """
    if not sensitive:
        _set_json(target, field, value)
    elif _plain_json(getattr(target, field), True, cipher) != canonical_json(value):
        setattr(target, field, cipher.encrypt(value))


def _current_version(session: Session, environment: Environment) -> int:
    return get_latest_version_numbers(session, [environment.id])[environment.id]


def _check_revision(item: FeatureFlag | FlagEnvironmentState, expected: int) -> None:
    """Refuse an edit based on old data. Requires the organization lock."""
    if item.revision != expected:
        raise ConflictError(
            f"Someone else changed this flag: it is now at revision {item.revision}, "
            f"not {expected}. Load it again before editing."
        )


def _set_json(target: FeatureFlag | FlagEnvironmentState, field: str, value: Any) -> None:
    """Assign a JSON column if its content differs.

    SQLAlchemy compares with ==, which would miss a change from 1 to true.
    """
    if canonical_json(getattr(target, field)) != canonical_json(value):
        setattr(target, field, value)
        flag_modified(target, field)


def _get_active_flag(session: Session, organization_id: uuid.UUID, key: str) -> FeatureFlag:
    flag = get_flag(session, organization_id, key)
    if flag.archived_at is not None:
        raise ConflictError(f"Flag '{key}' is archived")
    return flag


def _all_environments(session: Session, organization_id: uuid.UUID) -> Sequence[Environment]:
    return session.scalars(
        select(Environment).where(Environment.organization_id == organization_id)
    ).all()


def _initial_state(flag: FeatureFlag, environment: Environment) -> FlagEnvironmentState:
    """New flags start disabled everywhere, so creating one never changes behaviour."""
    is_boolean = flag.value_type is ValueType.BOOLEAN
    return FlagEnvironmentState(
        environment_id=environment.id,
        flag_id=flag.id,
        organization_id=flag.organization_id,
        enabled=False,
        value=True if is_boolean else flag.default_value,
        rollout_percentage=100,
        rules=[],
    )
