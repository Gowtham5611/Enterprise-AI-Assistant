"""Enforce visibility='private' on existing user-uploaded docs."""

import sqlalchemy as sa
from alembic import op

revision = "0004_private_user_uploads"
down_revision = "0003_doc_progress_hash"
branch_labels = None
depends_on = None

SEEDED_FILENAMES = (
    "HR_Policy.pdf",
    "Salary_Report.xlsx",
    "Company_Rules.pdf",
    "Annual_Report.pdf",
    "Project_Report.docx",
    "employees_leaves.csv",
)


def upgrade() -> None:
    placeholders = ", ".join(f"'{name}'" for name in SEEDED_FILENAMES)
    op.execute(
        sa.text(
            f"UPDATE documents SET visibility = 'private' "
            f"WHERE filename NOT IN ({placeholders}) AND visibility = 'company'"
        )
    )


def downgrade() -> None:
    pass
