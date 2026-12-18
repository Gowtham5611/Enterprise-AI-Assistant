"""Add document_ids scope list to conversations."""

import sqlalchemy as sa
from alembic import op

revision = "0007_conv_document_ids"
down_revision = "0006_approval_quotas"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column(
            "document_ids",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )


def downgrade() -> None:
    op.drop_column("conversations", "document_ids")
