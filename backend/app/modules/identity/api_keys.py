"""Keys with which SDKs read the configuration of one environment."""

import secrets
import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionDep, paginate
from app.core.errors import NotFoundError, UnauthenticatedError
from app.core.secrets import hash_token, new_token
from app.modules.audit import service as audit
from app.modules.configuration.models import Environment
from app.modules.configuration.service import get_environment
from app.modules.identity.access import Access, Credentials
from app.modules.identity.models import ApiKey


@dataclass(frozen=True)
class SdkAccess:
    """An application that identified itself with an API key."""

    api_key_id: uuid.UUID
    environment_id: uuid.UUID


def _get_sdk_access(session: SessionDep, credentials: Credentials) -> SdkAccess:
    if credentials is not None:
        key = session.scalar(
            select(ApiKey).where(
                ApiKey.key_hash == hash_token(credentials.credentials),
                ApiKey.revoked_at.is_(None),
            )
        )
        if key is not None:
            return SdkAccess(key.id, key.environment_id)
    raise UnauthenticatedError("The API key is missing, wrong or revoked")


SdkAccessDep = Annotated[SdkAccess, Depends(_get_sdk_access)]


def create_api_key(
    session: Session, access: Access, environment_key: str, name: str
) -> tuple[ApiKey, str]:
    """Return the new key's record and the key itself, which cannot be read again."""
    environment = get_environment(session, access.organization_id, environment_key)
    # The first part identifies the key in lists, logs and file names. It is not secret.
    prefix = f"cmk_{secrets.token_hex(6)}"
    key = new_token(prefix)
    api_key = ApiKey(
        environment_id=environment.id, name=name, key_prefix=prefix, key_hash=hash_token(key)
    )
    session.add(api_key)
    session.flush()
    _record(session, access, "api_key.created", environment, api_key)
    return api_key, key


def list_api_keys(
    session: Session, organization_id: uuid.UUID, environment_key: str, limit: int, offset: int
) -> tuple[Sequence[ApiKey], int]:
    environment = get_environment(session, organization_id, environment_key)
    statement = (
        select(ApiKey).where(ApiKey.environment_id == environment.id).order_by(ApiKey.id.desc())
    )
    return paginate(session, statement, limit, offset)


def revoke_api_key(
    session: Session, access: Access, environment_key: str, api_key_id: uuid.UUID
) -> None:
    """Make a key unusable. Repeating this is harmless."""
    environment = get_environment(session, access.organization_id, environment_key)
    api_key = session.scalar(
        select(ApiKey)
        .where(ApiKey.id == api_key_id, ApiKey.environment_id == environment.id)
        .with_for_update()
    )
    if api_key is None:
        raise NotFoundError("API key not found")
    if api_key.revoked_at is None:
        api_key.revoked_at = datetime.now(UTC)
        _record(session, access, "api_key.revoked", environment, api_key)
    session.flush()


def find_revoked(session: Session, ids: Collection[uuid.UUID]) -> Sequence[uuid.UUID]:
    return session.scalars(
        select(ApiKey.id).where(ApiKey.id.in_(ids), ApiKey.revoked_at.is_not(None))
    ).all()


def get_names(session: Session, ids: Collection[uuid.UUID]) -> dict[uuid.UUID, str]:
    rows = session.execute(select(ApiKey.id, ApiKey.name).where(ApiKey.id.in_(ids)))
    return {api_key_id: name for api_key_id, name in rows}


def _record(
    session: Session, access: Access, action: str, environment: Environment, api_key: ApiKey
) -> None:
    details = {"environment": environment.key, "name": api_key.name}
    audit.record_change(session, access, action, "api_key", api_key.key_prefix, details)
