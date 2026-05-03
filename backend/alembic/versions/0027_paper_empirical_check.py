"""add empirical_check_results to papers

Revision ID: 0027_paper_empirical_check
Revises: 0026_paper_reference_findings
Create Date: 2026-05-01
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy import inspect

revision: str = "0027_paper_empirical_check"
down_revision: str = "0026_paper_reference_findings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_columns = {column["name"] for column in inspector.get_columns("papers")}

    if "empirical_check_results" not in existing_columns:
        op.add_column("papers", sa.Column("empirical_check_results", JSONB, nullable=True))


def downgrade() -> None:
    op.drop_column("papers", "empirical_check_results")
