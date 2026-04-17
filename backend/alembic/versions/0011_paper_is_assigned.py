"""Add is_assigned flag to papers.

Tracks whether a paper has at least one reviewer assignment. The flag is
maintained by the assignment-creation path and is used by the coordinator
dashboard to surface papers still awaiting a reviewer.

Revision ID: 0011_paper_is_assigned
Revises: 0010_game_scores
Create Date: 2026-04-17
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0011_paper_is_assigned"
down_revision: Union[str, None] = "0010_game_scores"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "papers",
        sa.Column(
            "is_assigned",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    # Backfill: any paper that already has at least one assignment is considered assigned.
    op.execute(
        """
        UPDATE papers
        SET is_assigned = true
        WHERE paper_id IN (SELECT DISTINCT paper_id FROM assignments)
        """
    )


def downgrade() -> None:
    op.drop_column("papers", "is_assigned")
