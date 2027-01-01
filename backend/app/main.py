"""Application entry point: uvicorn --factory app.main:create_app"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from redis import Redis
from sqlalchemy.orm import sessionmaker

from app.core.config import AppEnvironment, Settings, get_settings, split_keys
from app.core.database import create_database_engine
from app.core.errors import register_error_handlers
from app.core.logs import configure_logging
from app.core.metrics import Metrics
from app.core.requests import RequestMiddleware
from app.core.secrets import ValueCipher
from app.modules.audit.router import router as audit_router
from app.modules.configuration.router import router as configuration_router
from app.modules.distribution.connections_router import router as connections_router
from app.modules.distribution.hub import Hub
from app.modules.distribution.router import router as distribution_router
from app.modules.distribution.worker import distribution
from app.modules.identity.api_key_router import router as api_key_router
from app.modules.identity.router import router as identity_router
from app.modules.rollout.router import router as rollout_router


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application. Tests pass settings that point to a test database."""
    settings = settings or get_settings()
    configure_logging(settings)
    engine = create_database_engine(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with distribution(
            settings, app.state.session_factory, app.state.hub, app.state.metrics
        ):
            yield
        app.state.redis.close()
        engine.dispose()

    app = FastAPI(
        title="ConfigMesh API",
        version="0.1.0",
        lifespan=lifespan,
        # Also switches off /docs, which is made from it.
        openapi_url=None if settings.app_env is AppEnvironment.PRODUCTION else "/openapi.json",
    )
    # Objects stay readable after commit, while the response is being built.
    app.state.session_factory = sessionmaker(engine, expire_on_commit=False)
    app.state.settings = settings
    app.state.hub = Hub()
    app.state.metrics = metrics = Metrics()
    metrics.sdk_connections.set_function(lambda: len(app.state.hub.subscriptions()))
    app.state.cipher = ValueCipher(split_keys(settings.encryption_keys))
    # For login attempts. A slow Redis must not hold up a login for long.
    app.state.redis = Redis.from_url(str(settings.redis_url), socket_timeout=1)
    register_error_handlers(app)
    app.add_middleware(RequestMiddleware, metrics=metrics)

    api = APIRouter(prefix="/api/v1")
    api.include_router(identity_router)
    api.include_router(api_key_router)
    api.include_router(configuration_router)
    api.include_router(rollout_router)
    api.include_router(distribution_router)
    api.include_router(connections_router)
    api.include_router(audit_router)
    app.include_router(api)

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        """Report that the process is running. Does not check the database."""
        return {"status": "ok"}

    # async, because the number of connected SDKs may only be read in the event loop.
    @app.get("/metrics", include_in_schema=False)
    async def get_metrics() -> Response:
        """Numbers for monitoring. Contains nothing about customers."""
        return Response(generate_latest(metrics.registry), media_type=CONTENT_TYPE_LATEST)

    return app
