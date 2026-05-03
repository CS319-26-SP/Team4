"""merge_reference_and_empirical_branches

Revision ID: 356d7f8954ef
Revises: 0014_paper_empirical_check, 0025
Create Date: 2026-05-03 09:17:48.441943
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '356d7f8954ef'
down_revision: Union[str, None] = ('0014_paper_empirical_check', '0025')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
