"""rollout percentage and rules"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The defaults keep existing flags as they were: enabled means enabled for everyone.
    op.add_column(
        "flag_environment_states",
        sa.Column(
            "rollout_percentage", sa.Integer(), server_default=sa.text("100"), nullable=False
        ),
    )
    op.add_column(
        "flag_environment_states",
        sa.Column(
            "rules",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        op.f("ck_flag_environment_states_rollout_percentage_range"),
        "flag_environment_states",
        "rollout_percentage BETWEEN 0 AND 100",
    )


def downgrade() -> None:
    op.drop_column("flag_environment_states", "rules")
    op.drop_column("flag_environment_states", "rollout_percentage")  # Also drops its CHECK.
