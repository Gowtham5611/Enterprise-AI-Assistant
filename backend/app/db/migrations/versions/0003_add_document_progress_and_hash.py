"""Add stage, progress_percent, and content_hash columns to documents."""

import sqlalchemy as sa
from alembic import op

revision = "0003_doc_progress_hash"
down_revision = "0002_add_hot_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("stage", sa.String(length=128), nullable=True))
    op.add_column(
        "documents",
        sa.Column("progress_percent", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("documents", sa.Column("content_hash", sa.String(length=64), nullable=True))
    op.create_index("ix_documents_content_hash", "documents", ["content_hash"])


def downgrade() -> None:
    op.drop_index("ix_documents_content_hash", table_name="documents")
    op.drop_column("documents", "content_hash")
    op.drop_column("documents", "progress_percent")
    op.drop_column("documents", "stage")
