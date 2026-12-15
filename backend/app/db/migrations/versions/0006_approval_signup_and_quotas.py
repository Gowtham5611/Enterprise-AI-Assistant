"""Add user approval workflow fields, per-user quotas, and conversation/message metadata."""

import sqlalchemy as sa
from alembic import op

revision = "0006_approval_quotas"
down_revision = "0005_coverage_report"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
    )
    op.create_index("ix_users_status", "users", ["status"])
    op.add_column(
        "users",
        sa.Column("requested_department", sa.String(length=128), nullable=True),
    )
    op.add_column("users", sa.Column("approved_by", sa.Uuid(), nullable=True))
    op.add_column("users", sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("quota_max_documents", sa.Integer(), nullable=True))
    op.add_column("users", sa.Column("quota_max_storage_mb", sa.Integer(), nullable=True))
    op.add_column("users", sa.Column("quota_daily_chat_messages", sa.Integer(), nullable=True))
    op.add_column("users", sa.Column("quota_daily_image_analyses", sa.Integer(), nullable=True))
    op.add_column("users", sa.Column("quota_daily_research_jobs", sa.Integer(), nullable=True))
    op.execute("UPDATE users SET status = 'disabled' WHERE is_active = false")
    op.execute("UPDATE users SET status = 'active' WHERE is_active = true")

    op.add_column(
        "conversations",
        sa.Column(
            "answer_mode",
            sa.String(length=32),
            nullable=False,
            server_default="ground_only",
        ),
    )
    op.add_column(
        "messages",
        sa.Column(
            "attachments",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )
    op.add_column(
        "messages",
        sa.Column("verification_status", sa.String(length=32), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("messages", "verification_status")
    op.drop_column("messages", "attachments")
    op.drop_column("conversations", "answer_mode")
    op.drop_index("ix_users_status", table_name="users")
    op.drop_column("users", "quota_daily_research_jobs")
    op.drop_column("users", "quota_daily_image_analyses")
    op.drop_column("users", "quota_daily_chat_messages")
    op.drop_column("users", "quota_max_storage_mb")
    op.drop_column("users", "quota_max_documents")
    op.drop_column("users", "approved_at")
    op.drop_column("users", "approved_by")
    op.drop_column("users", "requested_department")
    op.drop_column("users", "status")
