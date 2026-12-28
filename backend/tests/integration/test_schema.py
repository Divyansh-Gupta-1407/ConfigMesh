"""Guarantees made by the database itself, independent of application code."""

from uuid import uuid7

import pytest
from alembic import command
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.config import Settings
from tests.integration.conftest import Tenant, alembic_config, recreate_database


def test_migrations_match_the_models(settings: Settings) -> None:
    command.check(alembic_config(settings))


def test_migrations_can_be_reversed_and_reapplied() -> None:
    settings = recreate_database("_test_migrations")
    config = alembic_config(settings)
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    engine = create_engine(str(settings.database_url))
    assert inspect(engine).get_table_names() == ["alembic_version"]
    engine.dispose()
    command.upgrade(config, "head")


def test_upgrade_keeps_existing_flags_on_for_everyone() -> None:
    settings = recreate_database("_test_migrations")
    config = alembic_config(settings)
    command.upgrade(config, "0001")
    shared_id = uuid7()
    engine = create_engine(str(settings.database_url))
    with engine.begin() as connection:
        for statement in (
            "INSERT INTO organizations (id, key, name) VALUES (:id, 'org', 'Org')",
            "INSERT INTO environments (id, organization_id, key, name)"
            " VALUES (:id, :id, 'production', 'Production')",
            "INSERT INTO feature_flags"
            " (id, organization_id, key, name, description, value_type, default_value)"
            " VALUES (:id, :id, 'flag', 'Flag', '', 'boolean', 'false')",
            "INSERT INTO flag_environment_states"
            " (environment_id, flag_id, organization_id, enabled, value)"
            " VALUES (:id, :id, :id, true, 'true')",
        ):
            connection.execute(text(statement), {"id": shared_id})
    command.upgrade(config, "head")
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT enabled, rollout_percentage, rules FROM flag_environment_states")
        ).one()
    engine.dispose()
    assert tuple(row) == (True, 100, [])


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE configuration_versions SET snapshot = '{}'",
        "DELETE FROM configuration_versions",
        "TRUNCATE configuration_versions",
    ],
)
def test_saved_versions_cannot_be_changed(engine: Engine, tenant: Tenant, statement: str) -> None:
    tenant.add_environment("production")
    with pytest.raises(DBAPIError, match="immutable"), engine.begin() as connection:
        connection.execute(text(statement))


def test_flag_cannot_be_connected_to_another_organization(
    engine: Engine, tenant: Tenant, other_tenant: Tenant
) -> None:
    flag = tenant.add_flag("flag")
    environment = other_tenant.add_environment("production")
    insert = text(
        "INSERT INTO flag_environment_states"
        " (environment_id, flag_id, organization_id, enabled, value)"
        " VALUES (:environment, :flag, :organization, true, 'true')"
    )
    for organization in (tenant.id, other_tenant.id):
        with pytest.raises(IntegrityError, match="foreign key"), engine.begin() as connection:
            connection.execute(
                insert,
                {
                    "environment": environment["id"],
                    "flag": flag["id"],
                    "organization": organization,
                },
            )
