"""merge heads: 0019 and 0013_paper_reference_findings

Revision ID: 0020
Revises: 0019, 0013_paper_reference_findings
Create Date: 2026-05-02

"""

from typing import Sequence, Union

revision: str = "0020"
down_revision: Union[str, tuple] = ("0019", "0013_paper_reference_findings")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
