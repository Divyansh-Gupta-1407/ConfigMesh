from fastapi import APIRouter

from app.core.database import SessionDep
from app.core.schemas import Limit, Offset, Page
from app.modules.audit import service
from app.modules.audit.schemas import AuditEntryRead
from app.modules.identity.access import AdministerAccess, PlatformAdministrator

router = APIRouter(tags=["audit log"])


@router.get("/organizations/{organization_id}/audit-log")
def list_organization_entries(
    access: AdministerAccess, session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> Page[AuditEntryRead]:
    """List what happened in an organization, newest first."""
    items, total = service.list_entries(session, access.organization_id, limit, offset)
    return Page(items=[AuditEntryRead.model_validate(item) for item in items], total=total)


@router.get("/audit-log")
def list_all_entries(
    _: PlatformAdministrator, session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> Page[AuditEntryRead]:
    """List what happened on the whole platform, newest first."""
    items, total = service.list_entries(session, None, limit, offset)
    return Page(items=[AuditEntryRead.model_validate(item) for item in items], total=total)
