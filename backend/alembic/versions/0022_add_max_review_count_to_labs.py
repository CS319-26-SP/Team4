"""Add max_review_count to labs

Revision ID: 0022
Revises: 0021
Create Date: 2026-05-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "labs",
        sa.Column("max_review_count", sa.Integer(), nullable=False, server_default="7"),
    )


def downgrade() -> None:
    op.drop_column("labs", "max_review_count")
