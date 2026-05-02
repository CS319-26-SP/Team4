"""Add link column to venues and venue_requests

Revision ID: 0024
Revises: 0023
Create Date: 2026-05-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("venues", sa.Column("link", sa.String(2048), nullable=True))
    op.add_column("venue_requests", sa.Column("link", sa.String(2048), nullable=True))


def downgrade() -> None:
    op.drop_column("venues", "link")
    op.drop_column("venue_requests", "link")
