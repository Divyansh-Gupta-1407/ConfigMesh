"""Application entry point: uvicorn --factory app.main:create_app"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, get_settings
from app.core.database import create_database_engine
from app.core.errors import register_error_handlers
from app.modules.configuration.router import router as configuration_router
from app.modules.distribution.hub import Hub
from app.modules.distribution.router import router as distribution_router
from app.modules.distribution.worker import distribution
from app.modules.identity.router import router as identity_router
from app.modules.rollout.router import router as rollout_router


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application. Tests pass settings that point to a test database."""
    settings = settings or get_settings()
    logging.basicConfig(level=settings.log_level)
    engine = create_database_engine(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with distribution(settings, app.state.session_factory, app.state.hub):
            yield
        engine.dispose()

    app = FastAPI(title="ConfigMesh API", version="0.1.0", lifespan=lifespan)
    # Objects stay readable after commit, while the response is being built.
    app.state.session_factory = sessionmaker(engine, expire_on_commit=False)
    app.state.settings = settings
    app.state.hub = Hub()
    register_error_handlers(app)

    api = APIRouter(prefix="/api/v1")
    api.include_router(identity_router)
    api.include_router(configuration_router)
    api.include_router(rollout_router)
    api.include_router(distribution_router)
    app.include_router(api)

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        """Report that the process is running. Does not check the database."""
        return {"status": "ok"}

    return app
