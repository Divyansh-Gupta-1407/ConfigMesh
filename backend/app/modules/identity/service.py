import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import flush_or_conflict, paginate
from app.core.errors import NotFoundError
from app.modules.identity.models import Organization
from app.modules.identity.schemas import OrganizationCreate, OrganizationUpdate


def create_organization(session: Session, data: OrganizationCreate) -> Organization:
    organization = Organization(key=data.key, name=data.name)
    session.add(organization)
    flush_or_conflict(session, f"Organization '{data.key}' already exists")
    return organization


def list_organizations(
    session: Session, limit: int, offset: int
) -> tuple[Sequence[Organization], int]:
    return paginate(session, select(Organization).order_by(Organization.key), limit, offset)


def get_organization(session: Session, organization_id: uuid.UUID) -> Organization:
    organization = session.get(Organization, organization_id)
    if organization is None:
        raise NotFoundError("Organization not found")
    return organization


def update_organization(
    session: Session, organization_id: uuid.UUID, data: OrganizationUpdate
) -> Organization:
    organization = get_organization(session, organization_id)
    organization.name = data.name
    session.flush()
    return organization


def lock_organization(session: Session, organization_id: uuid.UUID) -> None:
    """Make other configuration writers in this organization wait for this transaction.

    Call this before reading anything the change depends on: data read earlier may
    be out of date by the time the lock is granted. Reads are never blocked.
    """
    statement = (
        select(Organization.id)
        .where(Organization.id == organization_id)
        .with_for_update(key_share=True)
    )
    if session.scalar(statement) is None:
        raise NotFoundError("Organization not found")
