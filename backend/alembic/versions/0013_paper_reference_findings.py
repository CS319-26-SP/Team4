"""add reference_findings to papers

Revision ID: 0013_paper_reference_findings
Revises: 0012_venue_requests
Create Date: 2026-04-29
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0013_paper_reference_findings"
down_revision: str = "0012_venue_requests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE papers ADD COLUMN IF NOT EXISTS reference_findings JSONB")


def downgrade() -> None:
    op.drop_column("papers", "reference_findings")
