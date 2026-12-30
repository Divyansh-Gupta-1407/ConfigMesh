import uuid

from fastapi import APIRouter

from app.core.database import SessionDep
from app.core.schemas import Limit, Offset, Page, PathKey
from app.modules.identity import api_keys
from app.modules.identity.access import AdministerAccess
from app.modules.identity.schemas import ApiKeyCreate, ApiKeyCreated, ApiKeyRead

router = APIRouter(
    prefix="/organizations/{organization_id}/environments/{environment_key}/api-keys",
    tags=["API keys"],
)


@router.post("", status_code=201)
def create_api_key(
    environment_key: PathKey, data: ApiKeyCreate, access: AdministerAccess, session: SessionDep
) -> ApiKeyCreated:
    """Create a key for SDKs. This response is the only time it is shown."""
    api_key, key = api_keys.create_api_key(session, access, environment_key, data.name)
    return ApiKeyCreated(**ApiKeyRead.model_validate(api_key).model_dump(), key=key)


@router.get("")
def list_api_keys(
    environment_key: PathKey,
    access: AdministerAccess,
    session: SessionDep,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[ApiKeyRead]:
    items, total = api_keys.list_api_keys(
        session, access.organization_id, environment_key, limit, offset
    )
    return Page(items=[ApiKeyRead.model_validate(item) for item in items], total=total)


@router.delete("/{api_key_id}", status_code=204)
def revoke_api_key(
    environment_key: PathKey, api_key_id: uuid.UUID, access: AdministerAccess, session: SessionDep
) -> None:
    """Revoke a key. New requests fail at once; open event streams end within a minute."""
    api_keys.revoke_api_key(session, access, environment_key, api_key_id)
