"""Create lab_requests table for admin-gated lab onboarding

Revision ID: 0021
Revises: 0020
Create Date: 2026-04-30
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lab_requests",
        sa.Column("request_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("title", sa.String(50), nullable=True),
        sa.Column("university", sa.String(255), nullable=True),
        sa.Column("department", sa.String(255), nullable=True),
        sa.Column("lab_name", sa.String(255), nullable=False),
        sa.Column("research_area", sa.String(255), nullable=True),
        sa.Column("team_size", sa.String(50), nullable=True),
        sa.Column("website", sa.String(255), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("decline_reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_lab_requests_email", "lab_requests", ["email"])
    op.create_index("ix_lab_requests_status", "lab_requests", ["status"])


def downgrade() -> None:
    op.drop_index("ix_lab_requests_status", table_name="lab_requests")
    op.drop_index("ix_lab_requests_email", table_name="lab_requests")
    op.drop_table("lab_requests")
