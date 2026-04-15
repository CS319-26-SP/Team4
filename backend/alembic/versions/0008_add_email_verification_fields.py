"""Add email verification fields to users

Revision ID: 0008_email_verify
Revises: 0007_lab_invitations
Create Date: 2026-04-15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers
revision: str = "0008_email_verify"
down_revision: str | None = "0007_lab_invitations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("is_email_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("users", sa.Column("email_verification_token", sa.String(255), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "email_verification_token")
    op.drop_column("users", "is_email_verified")
