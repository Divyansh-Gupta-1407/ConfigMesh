"""Gives every request an ID, a log line and metrics."""

import logging
import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logs import details, request_id
from app.core.metrics import Metrics

logger = logging.getLogger(__name__)

HEADER = "X-Request-ID"
_ACCEPTABLE_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}
# Asked for every few seconds, so their lines would hide everything else.
_QUIET_PATHS = {"/health", "/metrics"}


class RequestMiddleware:
    """Plain ASGI, because Starlette's BaseHTTPMiddleware interferes with event streams."""

    def __init__(self, app: ASGIApp, metrics: Metrics) -> None:
        self._app = app
        self._metrics = metrics

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        # A caller may choose the ID, to find its request in our log as well.
        given = Headers(scope=scope).get(HEADER, "")
        id_ = given if _ACCEPTABLE_ID.fullmatch(given) else uuid.uuid4().hex
        # Never reset: each request has its own context, and uvicorn logs errors after us.
        request_id.set(id_)
        start = time.perf_counter()
        status: int | None = None

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)[HEADER] = id_
                self._measure(scope, status, time.perf_counter() - start)
            await send(message)

        try:
            await self._app(scope, receive, send_with_id)
        except Exception:
            if status is None:
                response = JSONResponse({"detail": "Internal error"}, status_code=500)
                await response(scope, receive, send_with_id)
            raise  # uvicorn logs it.
        finally:
            self._log(scope, status, time.perf_counter() - start)

    def _measure(self, scope: Scope, status: int, seconds: float) -> None:
        method = scope["method"] if scope["method"] in _METHODS else "OTHER"
        # The pattern, such as /users/{user_id}, not the address itself. FastAPI leaves out
        # the common prefix /api/v1.
        route = getattr(scope.get("route"), "path", "unknown")
        self._metrics.requests.labels(method, route, status).inc()
        self._metrics.request_seconds.labels(method, route).observe(seconds)

    def _log(self, scope: Scope, status: int | None, seconds: float) -> None:
        if scope["path"] in _QUIET_PATHS and status == 200:
            return
        level = logging.WARNING if status is None or status >= 500 else logging.INFO
        facts = details(
            method=scope["method"],
            # Still encoded, so it cannot contain line breaks. The query is left out.
            path=scope["raw_path"].decode("ascii", "replace")[:500],
            status=status,
            # For a stream, how long it was open.
            duration_ms=round(seconds * 1000, 1),
        )
        logger.log(level, "Request", extra=facts)
