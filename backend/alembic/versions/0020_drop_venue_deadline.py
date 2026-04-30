"""Drop deadline from venues and venue_requests

Revision ID: 0020
Revises: 0019
Create Date: 2026-04-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("venues", "deadline")
    op.drop_column("venue_requests", "deadline")


def downgrade() -> None:
    op.add_column("venues", sa.Column("deadline", sa.DateTime(timezone=True), nullable=True))
    op.add_column("venue_requests", sa.Column("deadline", sa.DateTime(timezone=True), nullable=True))
