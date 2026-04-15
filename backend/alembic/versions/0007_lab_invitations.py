"""Add lab_invitations table

Revision ID: 0007_lab_invitations
Revises: 0006_phase4
Create Date: 2026-04-14
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID


revision: str = "0007_lab_invitations"
down_revision: Union[str, None] = "0006_phase4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "lab_invitations",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("lab_id", UUID(as_uuid=True), sa.ForeignKey("labs.lab_id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(8), nullable=False),
        sa.Column("token", sa.String(64), nullable=False),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("max_uses", sa.Integer(), nullable=True),
        sa.Column("uses_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("revoked", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.UniqueConstraint("code", name="uq_lab_invitations_code"),
        sa.UniqueConstraint("token", name="uq_lab_invitations_token"),
    )
    op.create_index("idx_lab_invitations_lab_id", "lab_invitations", ["lab_id"])


def downgrade() -> None:
    op.drop_index("idx_lab_invitations_lab_id", table_name="lab_invitations")
    op.drop_table("lab_invitations")
