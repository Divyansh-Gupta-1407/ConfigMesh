"""security"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "platform_administrator", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
    )
    op.add_column("users", sa.Column("password_hash", sa.String(length=255), nullable=True))
    op.add_column("users", sa.Column("setup_token_hash", sa.String(length=64), nullable=True))
    op.add_column(
        "users", sa.Column("setup_token_expires_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("users", sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True))
    op.create_unique_constraint(op.f("uq_users_setup_token_hash"), "users", ["setup_token_hash"])

    op.create_table(
        "user_sessions",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_user_sessions_user_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_user_sessions_token_hash")),
    )
    op.create_index(op.f("ix_user_sessions_user_id"), "user_sessions", ["user_id"], unique=False)

    # Nothing has used memberships before this version, so no row has the old role.
    _set_roles(["viewer", "developer", "release_manager", "organization_administrator"])

    op.add_column(
        "environments",
        sa.Column("protected", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "feature_flags",
        sa.Column("sensitive", sa.Boolean(), server_default=sa.false(), nullable=False),
    )

    op.alter_column("audit_logs", "organization_id", nullable=True)
    op.execute("""
        CREATE FUNCTION reject_audit_log_change() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit logs are immutable';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER audit_logs_immutable
        BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_logs
        FOR EACH STATEMENT EXECUTE FUNCTION reject_audit_log_change()
    """)


def downgrade() -> None:
    # Fails, changing nothing, if data exists that the older schema cannot hold.
    op.execute("DROP TRIGGER audit_logs_immutable ON audit_logs")
    op.execute("DROP FUNCTION reject_audit_log_change()")
    op.alter_column("audit_logs", "organization_id", nullable=False)
    op.drop_column("feature_flags", "sensitive")
    op.drop_column("environments", "protected")
    _set_roles(["platform_administrator", "developer", "release_manager", "viewer"])
    op.drop_table("user_sessions")
    op.drop_constraint(op.f("uq_users_setup_token_hash"), "users", type_="unique")
    for column in (
        "disabled_at",
        "setup_token_expires_at",
        "setup_token_hash",
        "password_hash",
        "platform_administrator",
    ):
        op.drop_column("users", column)


def _set_roles(names: list[str]) -> None:
    constraint = op.f("ck_memberships_role")
    op.drop_constraint(constraint, "memberships", type_="check")
    op.create_check_constraint(constraint, "memberships", sa.column("role").in_(names))
