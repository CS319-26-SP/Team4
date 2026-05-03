"""Add member_type to lab_members and lab_invitations

Revision ID: 0016
Revises: 0015_add_is_force_assigned
Create Date: 2026-04-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015_add_is_force_assigned"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    existing = [row[0] for row in conn.execute(sa.text(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name='lab_members' AND column_name='member_type'"
    ))]
    if "member_type" not in existing:
        op.add_column(
            "lab_members",
            sa.Column("member_type", sa.String(16), nullable=False, server_default="member"),
        )
    existing_inv = [row[0] for row in conn.execute(sa.text(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name='lab_invitations' AND column_name='member_type'"
    ))]
    if "member_type" not in existing_inv:
        op.add_column(
            "lab_invitations",
            sa.Column("member_type", sa.String(16), nullable=False, server_default="member"),
        )


def downgrade() -> None:
    op.drop_column("lab_members", "member_type")
    op.drop_column("lab_invitations", "member_type")
