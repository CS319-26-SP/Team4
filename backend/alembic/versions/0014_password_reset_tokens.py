"""Add password reset token fields to users

Revision ID: 0014
Revises: 0013_extension_decided_at
Create Date: 2026-04-29
"""

from alembic import op
import sqlalchemy as sa

revision = "0014"
down_revision = "0013_extension_decided_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("password_reset_token", sa.String(255), nullable=True))
    op.add_column(
        "users",
        sa.Column("password_reset_token_expires_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users", "password_reset_token_expires_at")
    op.drop_column("users", "password_reset_token")
