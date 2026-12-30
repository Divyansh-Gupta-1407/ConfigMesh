"""Recording and reading the audit log."""

import json
import uuid
from collections.abc import Collection, Mapping, Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.database import paginate
from app.modules.audit.models import AuditLog
from app.modules.identity.access import Access

HIDDEN = "(hidden)"


def record(
    session: Session,
    action: str,
    *,
    actor_user_id: uuid.UUID | None,
    organization_id: uuid.UUID | None,
    resource_type: str,
    resource_id: str,
    details: Mapping[str, Any] | None = None,
) -> None:
    """Add an entry to the caller's transaction, so it exists exactly when the change does.

    Details must never contain passwords, tokens or sensitive flag values.
    """
    session.add(
        AuditLog(
            action=action,
            actor_user_id=actor_user_id,
            organization_id=organization_id,
            resource_type=resource_type,
            resource_id=resource_id,
            details=dict(details or {}),
        )
    )


def list_entries(
    session: Session, organization_id: uuid.UUID | None, limit: int, offset: int
) -> tuple[Sequence[AuditLog], int]:
    """Return entries, newest first: one organization's, or all for None."""
    statement = (
        select(AuditLog)
        .options(joinedload(AuditLog.actor))
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    )
    if organization_id is not None:
        statement = statement.where(AuditLog.organization_id == organization_id)
    return paginate(session, statement, limit, offset)


def record_change(
    session: Session,
    access: Access,
    action: str,
    resource_type: str,
    resource_id: str,
    details: Mapping[str, Any] | None = None,
) -> None:
    """Record something a user did inside an organization."""
    record(
        session,
        action,
        actor_user_id=access.user.id,
        organization_id=access.organization_id,
        resource_type=resource_type,
        resource_id=resource_id,
        details=details,
    )


def changes(
    before: Mapping[str, Any], after: Mapping[str, Any], hidden: Collection[str] = ()
) -> dict[str, dict[str, Any]]:
    """Return the fields that differ, with both values. Hidden ones are named only."""
    result = {}
    for field, old in before.items():
        new = after[field]
        # Compared as JSON because Python treats 1 and True as equal.
        if json.dumps(old, sort_keys=True) != json.dumps(new, sort_keys=True):
            shown = field not in hidden
            result[field] = {"from": old if shown else HIDDEN, "to": new if shown else HIDDEN}
    return result
