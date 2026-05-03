"""add reference_findings to papers

Revision ID: 0026_paper_reference_findings
Revises: 0025
Create Date: 2026-04-29
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0026_paper_reference_findings"
down_revision: str = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("papers", sa.Column("reference_findings", JSONB, nullable=True))


def downgrade() -> None:
    op.drop_column("papers", "reference_findings")
