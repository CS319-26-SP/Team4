"""Add university/department/research_area/website to labs

Revision ID: 0023
Revises: 0022
Create Date: 2026-05-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("labs", sa.Column("university", sa.String(255), nullable=True))
    op.add_column("labs", sa.Column("department", sa.String(255), nullable=True))
    op.add_column("labs", sa.Column("research_area", sa.String(255), nullable=True))
    op.add_column("labs", sa.Column("website", sa.String(255), nullable=True))


def downgrade() -> None:
    op.drop_column("labs", "website")
    op.drop_column("labs", "research_area")
    op.drop_column("labs", "department")
    op.drop_column("labs", "university")
