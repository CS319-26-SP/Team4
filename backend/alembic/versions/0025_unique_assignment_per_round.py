"""Unique reviewer/paper/round constraint on assignments

Closes a race window where two coordinators could create the same
(paper, reviewer) assignment in parallel — the SELECT-then-INSERT dup
check in the API allowed both writes through. A partial unique index
on (paper_id, reviewer_id, paper_version) — scoped to non-NULL
paper_version so legacy pre-resubmit rows are excluded — pushes the
guarantee down to the database.

Revision ID: 0025
Revises: 0024
Create Date: 2026-05-03
"""

from alembic import op


revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


INDEX_NAME = "uq_assignments_paper_reviewer_round"


def upgrade() -> None:
    # First, drop any duplicate (paper_id, reviewer_id, paper_version) rows
    # that may have slipped in before this constraint existed. Keep the
    # earliest one (lowest created_at). Without this, the CREATE INDEX
    # statement would fail.
    op.execute(
        """
        DELETE FROM assignments a
        USING assignments b
        WHERE a.paper_id = b.paper_id
          AND a.reviewer_id = b.reviewer_id
          AND a.paper_version IS NOT NULL
          AND b.paper_version IS NOT NULL
          AND a.paper_version = b.paper_version
          AND a.created_at > b.created_at;
        """
    )

    op.execute(
        f"""
        CREATE UNIQUE INDEX {INDEX_NAME}
        ON assignments (paper_id, reviewer_id, paper_version)
        WHERE paper_version IS NOT NULL;
        """
    )


def downgrade() -> None:
    op.execute(f"DROP INDEX IF EXISTS {INDEX_NAME};")
