"""add requirements_link to venues

Revision ID: 0027
Revises: 0026
Create Date: 2026-05-03
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("venues", sa.Column("requirements_link", sa.String(length=2048), nullable=True))


def downgrade() -> None:
    op.drop_column("venues", "requirements_link")
