import uuid

from fastapi import APIRouter

from app.core.database import SessionDep
from app.core.schemas import Limit, Offset, Page
from app.modules.identity import service
from app.modules.identity.models import Organization
from app.modules.identity.schemas import OrganizationCreate, OrganizationRead, OrganizationUpdate

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.post("", status_code=201, response_model=OrganizationRead)
def create_organization(data: OrganizationCreate, session: SessionDep) -> Organization:
    return service.create_organization(session, data)


@router.get("")
def list_organizations(
    session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> Page[OrganizationRead]:
    items, total = service.list_organizations(session, limit, offset)
    return Page(items=[OrganizationRead.model_validate(item) for item in items], total=total)


@router.get("/{organization_id}", response_model=OrganizationRead)
def get_organization(organization_id: uuid.UUID, session: SessionDep) -> Organization:
    return service.get_organization(session, organization_id)


@router.patch("/{organization_id}", response_model=OrganizationRead)
def update_organization(
    organization_id: uuid.UUID, data: OrganizationUpdate, session: SessionDep
) -> Organization:
    return service.update_organization(session, organization_id, data)
