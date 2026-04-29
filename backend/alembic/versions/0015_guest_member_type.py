"""Add member_type to lab_members and lab_invitations

Revision ID: 0015
Revises: 0014
Create Date: 2026-04-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "lab_members",
        sa.Column("member_type", sa.String(16), nullable=False, server_default="member"),
    )
    op.add_column(
        "lab_invitations",
        sa.Column("member_type", sa.String(16), nullable=False, server_default="member"),
    )


def downgrade() -> None:
    op.drop_column("lab_members", "member_type")
    op.drop_column("lab_invitations", "member_type")
