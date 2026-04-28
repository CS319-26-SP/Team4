"""Add venue_requests table for author-initiated venue addition requests.

Revision ID: 0012_venue_requests
Revises: 0011_competitive_badges
Create Date: 2026-04-22
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.engine.reflection import Inspector

revision: str = "0012_venue_requests"
down_revision: Union[str, None] = "0011_competitive_badges"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = Inspector.from_engine(bind)
    if "venue_requests" not in inspector.get_table_names():
        op.create_table(
            "venue_requests",
            sa.Column("request_id", UUID(as_uuid=True), primary_key=True),
            sa.Column("lab_id", UUID(as_uuid=True), sa.ForeignKey("labs.lab_id", ondelete="CASCADE"), nullable=False),
            sa.Column("requested_by", UUID(as_uuid=True), sa.ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("type", sa.String(50), nullable=True),
            sa.Column("deadline", sa.DateTime(timezone=True), nullable=True),
            sa.Column("is_ai_recommended", sa.Boolean, nullable=False, server_default="false"),
            sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_venue_requests_lab_id", "venue_requests", ["lab_id"])


def downgrade() -> None:
    op.drop_index("ix_venue_requests_lab_id", table_name="venue_requests")
    op.drop_table("venue_requests")
