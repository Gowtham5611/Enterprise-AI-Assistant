"""Add coverage_report JSON column to documents."""

import sqlalchemy as sa
from alembic import op

revision = "0005_coverage_report"
down_revision = "0004_private_user_uploads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("coverage_report", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("documents", "coverage_report")
