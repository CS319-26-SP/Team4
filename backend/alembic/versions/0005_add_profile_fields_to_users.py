"""Add full_name and bilkent_id profile fields to users

Revision ID: 0005_profile_fields
Revises: 0004_phase3
Create Date: 2026-04-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0005_profile_fields"
down_revision: Union[str, None] = "0004_phase3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("full_name", sa.String(255), nullable=True))
    op.add_column("users", sa.Column("bilkent_id", sa.String(50), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "bilkent_id")
    op.drop_column("users", "full_name")
