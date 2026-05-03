"""Add AI settings to labs

Revision ID: 0026
Revises: a6221b66afc7
Create Date: 2026-05-03
"""

from alembic import op
import sqlalchemy as sa


revision = "0026"
down_revision = "a6221b66afc7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("labs", sa.Column("ai_provider", sa.String(length=32), nullable=True))
    op.add_column("labs", sa.Column("ai_api_key", sa.Text(), nullable=True))
    op.add_column("labs", sa.Column("ai_endpoint_url", sa.String(length=512), nullable=True))
    op.add_column("labs", sa.Column("ai_model_name", sa.String(length=255), nullable=True))
    op.add_column("labs", sa.Column("ai_effort", sa.String(length=16), nullable=True))
    op.add_column("labs", sa.Column("ai_system_instructions", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("labs", "ai_system_instructions")
    op.drop_column("labs", "ai_effort")
    op.drop_column("labs", "ai_model_name")
    op.drop_column("labs", "ai_endpoint_url")
    op.drop_column("labs", "ai_api_key")
    op.drop_column("labs", "ai_provider")