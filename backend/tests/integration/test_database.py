import pytest
from sqlalchemy import create_engine, text

from app.core.config import get_settings


@pytest.mark.integration
def test_configured_database_is_reachable() -> None:
    engine = create_engine(str(get_settings().database_url))
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        engine.dispose()
