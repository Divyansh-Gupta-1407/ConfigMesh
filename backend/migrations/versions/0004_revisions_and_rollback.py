"""revisions and rollback"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHANGE_TYPES = ["environment_created", "flag_created", "flag_updated", "flag_archived"]


def upgrade() -> None:
    for table in ("feature_flags", "flag_environment_states"):
        op.add_column(
            table, sa.Column("revision", sa.Integer(), server_default=sa.text("1"), nullable=False)
        )
    op.add_column(
        "configuration_versions", sa.Column("restored_version", sa.Integer(), nullable=True)
    )
    op.create_check_constraint(
        op.f("ck_configuration_versions_restored_version_older"),
        "configuration_versions",
        "restored_version < version",
    )
    _set_change_types([*CHANGE_TYPES, "rolled_back"])


def downgrade() -> None:
    # Fails, changing nothing, if there were rollbacks: versions are permanent, and the
    # older schema cannot describe these.
    _set_change_types(CHANGE_TYPES)
    op.drop_column("configuration_versions", "restored_version")  # Also drops its CHECK.
    for table in ("flag_environment_states", "feature_flags"):
        op.drop_column(table, "revision")


def _set_change_types(names: list[str]) -> None:
    constraint = op.f("ck_configuration_versions_change_type")
    op.drop_constraint(constraint, "configuration_versions", type_="check")
    op.create_check_constraint(
        constraint, "configuration_versions", sa.column("change_type").in_(names)
    )
