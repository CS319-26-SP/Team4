"""Add AI settings columns to labs (re-apply missed migration)

Revision ID: 0029
Revises: 0028
Create Date: 2026-05-03
"""

from alembic import op
import sqlalchemy as sa

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Use IF NOT EXISTS so this is safe to run even if columns already exist
    op.execute("ALTER TABLE labs ADD COLUMN IF NOT EXISTS ai_provider VARCHAR(32)")
    op.execute("ALTER TABLE labs ADD COLUMN IF NOT EXISTS ai_api_key TEXT")
    op.execute("ALTER TABLE labs ADD COLUMN IF NOT EXISTS ai_endpoint_url VARCHAR(512)")
    op.execute("ALTER TABLE labs ADD COLUMN IF NOT EXISTS ai_model_name VARCHAR(255)")
    op.execute("ALTER TABLE labs ADD COLUMN IF NOT EXISTS ai_effort VARCHAR(16)")
    op.execute("ALTER TABLE labs ADD COLUMN IF NOT EXISTS ai_system_instructions TEXT")


def downgrade() -> None:
    op.drop_column("labs", "ai_system_instructions")
    op.drop_column("labs", "ai_effort")
    op.drop_column("labs", "ai_model_name")
    op.drop_column("labs", "ai_endpoint_url")
    op.drop_column("labs", "ai_api_key")
    op.drop_column("labs", "ai_provider")
