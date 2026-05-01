"""add empirical_check_results to papers

Revision ID: 0014_paper_empirical_check
Revises: 0013_paper_reference_findings
Create Date: 2026-05-01
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0014_paper_empirical_check"
down_revision: str = "0013_paper_reference_findings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("papers", sa.Column("empirical_check_results", JSONB, nullable=True))


def downgrade() -> None:
    op.drop_column("papers", "empirical_check_results")
