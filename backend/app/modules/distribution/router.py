import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.database import SessionDep
from app.core.schemas import PathKey
from app.modules.configuration.service import get_environment
from app.modules.configuration.versions import get_latest_version_numbers
from app.modules.distribution.hub import Hub

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/organizations/{organization_id}/environments/{environment_key}",
    tags=["distribution"],
)


@router.get(
    "/events",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
def stream_events(
    organization_id: uuid.UUID, environment_key: PathKey, session: SessionDep, request: Request
) -> StreamingResponse:
    """Announce the current version, then each newer one, as Server-Sent Events.

    A client that falls behind receives only the newest version. The connection stays
    open; a comment is sent regularly so that both sides notice when it breaks.
    """
    environment = get_environment(session, organization_id, environment_key)
    state = request.app.state
    # The session above is closed before streaming starts, so an open stream does not
    # occupy a database connection.
    return StreamingResponse(
        _stream(state.settings, state.session_factory, state.hub, environment.id),
        media_type="text/event-stream",
        # The second header asks proxies such as nginx to pass data on immediately.
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


async def _stream(
    settings: Settings, factory: sessionmaker[Session], hub: Hub, environment_id: uuid.UUID
) -> AsyncIterator[str]:
    def read_version() -> int:
        with factory() as session:
            return get_latest_version_numbers(session, [environment_id])[environment_id]

    # Subscribe first, then read: a change between the two steps is not missed.
    with hub.subscribe(environment_id) as subscription:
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
            data = json.dumps({"version": version})
            yield f"event: configuration_updated\nid: {version}\ndata: {data}\n\n"
