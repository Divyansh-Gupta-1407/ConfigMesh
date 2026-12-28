"""Alembic entry point. Uses the same database settings as the application."""

from alembic import context

# Importing the models registers their tables on Base.metadata.
import app.modules.audit.models
import app.modules.configuration.models
import app.modules.distribution.models
import app.modules.identity.models  # noqa: F401
from app.core.config import Settings, get_settings
from app.core.database import Base, create_database_engine

if context.is_offline_mode():
    raise SystemExit("Offline mode (--sql) is not supported")

# Tests pass settings that point to a test database.
settings: Settings = context.config.attributes.get("settings") or get_settings()
engine = create_database_engine(settings)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
