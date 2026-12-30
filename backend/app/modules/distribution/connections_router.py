import uuid
from datetime import datetime

from fastapi import APIRouter, Request

from app.core.database import SessionDep
from app.core.schemas import PathKey, ResponseModel
from app.modules.configuration.service import get_environment
from app.modules.configuration.versions import get_latest_version_numbers
from app.modules.distribution.connections import load_connections
from app.modules.identity.access import ViewAccess
from app.modules.identity.api_keys import get_names

router = APIRouter(
    prefix="/organizations/{organization_id}/environments/{environment_key}",
    tags=["SDK connections"],
)


class ConnectionRead(ResponseModel):
    id: uuid.UUID
    api_key_name: str
    connected_at: datetime
    announced_version: int


class ConnectionList(ResponseModel):
    latest_version: int
    items: list[ConnectionRead]


@router.get("/sdk-connections")
def list_connections(
    environment_key: PathKey, access: ViewAccess, session: SessionDep, request: Request
) -> ConnectionList:
    """List the SDKs that are connected for updates, on all backend instances.

    Can be some seconds behind. SDKs without automatic updates are not connected.
    """
    environment = get_environment(session, access.organization_id, environment_key)
    connections = load_connections(request.app.state.redis, environment.id)
    names = get_names(session, {connection.api_key_id for connection in connections})
    return ConnectionList(
        latest_version=get_latest_version_numbers(session, [environment.id])[environment.id],
        items=[
            ConnectionRead(
                id=connection.id,
                api_key_name=names.get(connection.api_key_id, "unknown"),
                connected_at=connection.connected_at,
                announced_version=connection.version,
            )
            for connection in connections
        ],
    )
