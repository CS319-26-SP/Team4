"""merge alembic heads

Revision ID: a6221b66afc7
Revises: 0014_paper_empirical_check, 0025
Create Date: 2026-05-03 05:18:33.129349
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a6221b66afc7'
down_revision: Union[str, None] = ('0014_paper_empirical_check', '0025')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
