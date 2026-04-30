"""Add feedback_file_name and feedback_file_path to papers

Revision ID: 0017
Revises: 0016
Create Date: 2026-04-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


_NEW_STATUSES = (
    "draft",
    "awaiting_ai",
    "completing_details",
    "pending_coordinator_approval",
    "awaiting_assignment",
    "under_review",
    "pending_final_decision",
    "accepted",
    "rejected",
    "published",
)

_OLD_STATUSES = (
    "draft",
    "awaiting_ai",
    "completing_details",
    "pending_coordinator_approval",
    "awaiting_assignment",
    "under_review",
    "pending_final_decision",
    "accepted",
    "rejected",
)


def _status_in_clause(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def upgrade() -> None:
    conn = op.get_bind()
    existing = {
        row[0]
        for row in conn.execute(
            sa.text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name='papers'"
            )
        )
    }
    if "feedback_file_name" not in existing:
        op.add_column(
            "papers",
            sa.Column("feedback_file_name", sa.String(500), nullable=True),
        )
    if "feedback_file_path" not in existing:
        op.add_column(
            "papers",
            sa.Column("feedback_file_path", sa.String(500), nullable=True),
        )

    # Refresh the status CHECK constraint to allow the new "published" status.
    has_constraint = conn.execute(
        sa.text(
            "SELECT 1 FROM pg_constraint WHERE conname='ck_papers_status'"
        )
    ).scalar()
    if has_constraint:
        op.drop_constraint("ck_papers_status", "papers", type_="check")
    op.create_check_constraint(
        "ck_papers_status",
        "papers",
        f"status IN ({_status_in_clause(_NEW_STATUSES)})",
    )


def downgrade() -> None:
    op.drop_constraint("ck_papers_status", "papers", type_="check")
    op.create_check_constraint(
        "ck_papers_status",
        "papers",
        f"status IN ({_status_in_clause(_OLD_STATUSES)})",
    )
    op.drop_column("papers", "feedback_file_path")
    op.drop_column("papers", "feedback_file_name")
