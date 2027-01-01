import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Header, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.database import SessionDep
from app.core.logs import details
from app.core.metrics import Metrics
from app.core.schemas import ResponseModel
from app.modules.configuration.encryption import CipherDep
from app.modules.configuration.values import reveal_sensitive_values
from app.modules.configuration.versions import get_latest_version, get_latest_version_numbers
from app.modules.distribution.hub import Hub
from app.modules.identity.api_keys import SdkAccess, SdkAccessDep

logger = logging.getLogger(__name__)


class SdkConfiguration(ResponseModel):
    version: int
    snapshot: dict[str, Any]


# The only endpoints for API keys. The key determines the environment.
router = APIRouter(prefix="/sdk", tags=["SDK"])


@router.get(
    "/configuration",
    responses={304: {"description": "The client already has the latest version"}},
    response_model=SdkConfiguration,
)
def get_configuration(
    access: SdkAccessDep,
    session: SessionDep,
    cipher: CipherDep,
    response: Response,
    if_none_match: Annotated[str | None, Header()] = None,
) -> SdkConfiguration | Response:
    """Return the latest configuration of the key's environment.

    The ETag header is the version number. Sending it back as If-None-Match returns 304
    without a body if there is nothing newer.
    """
    # It may contain sensitive values, so proxies must not keep it.
    headers = {"Cache-Control": "no-store"}
    if if_none_match is not None:
        ids = [access.environment_id]
        number = get_latest_version_numbers(session, ids)[access.environment_id]
        if f'"{number}"' in if_none_match:
            return Response(status_code=304, headers={**headers, "ETag": f'"{number}"'})
    latest = get_latest_version(session, access.environment_id)
    response.headers.update({**headers, "ETag": f'"{latest.version}"'})
    return SdkConfiguration(
        version=latest.version, snapshot=reveal_sensitive_values(latest.snapshot, cipher)
    )


@router.get(
    "/events",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
def stream_events(access: SdkAccessDep, request: Request) -> StreamingResponse:
    """Announce the current version, then each newer one, as Server-Sent Events.

    A client that falls behind receives only the newest version. The connection stays
    open; a comment is sent regularly so that both sides notice when it breaks.
    """
    # The database session of the key check is closed before streaming starts, so an
    # open stream does not occupy a database connection.
    state = request.app.state
    return StreamingResponse(
        _stream(state.settings, state.session_factory, state.hub, state.metrics, access),
        media_type="text/event-stream",
        # The second header asks proxies such as nginx to pass data on immediately.
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


async def _stream(
    settings: Settings,
    factory: sessionmaker[Session],
    hub: Hub,
    metrics: Metrics,
    access: SdkAccess,
) -> AsyncIterator[str]:
    environment_id = access.environment_id

    def read_version() -> int:
        with factory() as session:
            return get_latest_version_numbers(session, [environment_id])[environment_id]

    # Subscribe first, then read: a change between the two steps is not missed.
    with hub.subscribe(environment_id, access.api_key_id) as subscription:
        metrics.sdk_connections_opened.inc()
        logger.info(
            "SDK connected",
            extra=details(environment_id=environment_id, api_key_id=access.api_key_id),
        )
        try:
            hub.announce(environment_id, await asyncio.to_thread(read_version))
        except SQLAlchemyError:
            logger.warning("Closed an event stream because the database is unavailable")
            return
        while True:
            try:
                async with asyncio.timeout(settings.heartbeat_seconds):
                    version = await subscription.next_version()
            except TimeoutError:
                yield ": heartbeat\n\n"
                continue
            if version is None:  # The API key was revoked.
                return
            data = json.dumps({"version": version})
            yield f"event: configuration_updated\nid: {version}\ndata: {data}\n\n"
