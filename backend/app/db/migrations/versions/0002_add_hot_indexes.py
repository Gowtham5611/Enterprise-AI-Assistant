"""Add composite indexes for hot usage_logs and documents queries.

Revision ID: 0002_add_hot_indexes
Revises: 0001_initial_schema
Create Date: 2026-12-06
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002_add_hot_indexes"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_usage_logs_user_created", "usage_logs", ["user_id", "created_at"])
    op.create_index("ix_documents_vis_dept", "documents", ["visibility", "department"])


def downgrade() -> None:
    op.drop_index("ix_documents_vis_dept", table_name="documents")
    op.drop_index("ix_usage_logs_user_created", table_name="usage_logs")
