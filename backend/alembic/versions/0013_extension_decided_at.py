"""Add extension_decided_at to assignments.

Revision ID: 0013_extension_decided_at
Revises: 0012_venue_requests
Create Date: 2026-04-28
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0013_extension_decided_at"
down_revision: Union[str, None] = "0012_venue_requests"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "assignments",
        sa.Column("extension_decided_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("assignments", "extension_decided_at")
