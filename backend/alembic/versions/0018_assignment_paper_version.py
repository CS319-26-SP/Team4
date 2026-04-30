"""Add paper_version to assignments and backfill existing rows

Revision ID: 0018
Revises: 0017
Create Date: 2026-04-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    existing = {
        row[0]
        for row in conn.execute(
            sa.text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name='assignments'"
            )
        )
    }
    if "paper_version" not in existing:
        op.add_column(
            "assignments",
            sa.Column("paper_version", sa.String(20), nullable=True),
        )

    # Backfill: assignments created at/after the paper's current submitted_at
    # belong to the current round, so stamp them with the paper's current
    # version. Older assignments are pre-resubmit history — we can't know
    # which version they ran under, so leave them NULL (the UI labels them
    # as "Earlier round").
    conn.execute(
        sa.text(
            """
            UPDATE assignments a
            SET paper_version = p.version
            FROM papers p
            WHERE a.paper_id = p.paper_id
              AND a.paper_version IS NULL
              AND (p.submitted_at IS NULL OR a.created_at >= p.submitted_at)
            """
        )
    )


def downgrade() -> None:
    op.drop_column("assignments", "paper_version")
