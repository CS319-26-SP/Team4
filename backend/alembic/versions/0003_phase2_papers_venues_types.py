"""Phase 2: Add venues, paper_types, papers, co_authors, paper_reviewer_history

Revision ID: 0003_phase2
Revises: 0002_phase1
Create Date: 2026-04-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID


# revision identifiers, used by Alembic.
revision: str = "0003_phase2"
down_revision: Union[str, None] = "0002_phase1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ------------------------------------------------------------------ #
    # 1. venues
    # ------------------------------------------------------------------ #
    op.create_table(
        "venues",
        sa.Column("venue_id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("type", sa.String(50), nullable=True),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_ai_recommended", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )

    # ------------------------------------------------------------------ #
    # 2. paper_types
    # ------------------------------------------------------------------ #
    op.create_table(
        "paper_types",
        sa.Column("type_id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("checklist_template", JSONB(), nullable=True),
    )

    # ------------------------------------------------------------------ #
    # 3. papers
    # ------------------------------------------------------------------ #
    op.create_table(
        "papers",
        sa.Column("paper_id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("short_description", sa.Text(), nullable=True),
        sa.Column("author_ids", ARRAY(UUID(as_uuid=True)), nullable=False),
        sa.Column("status", sa.String(30), server_default=sa.text("'draft'"), nullable=False),
        sa.Column("paper_type_id", UUID(as_uuid=True), sa.ForeignKey("paper_types.type_id"), nullable=True),
        sa.Column("venue_id", UUID(as_uuid=True), sa.ForeignKey("venues.venue_id"), nullable=True),
        sa.Column("lab_id", UUID(as_uuid=True), sa.ForeignKey("labs.lab_id"), nullable=False),
        sa.Column("subject_area", sa.String(255), nullable=True),
        sa.Column("keywords", ARRAY(sa.Text()), nullable=True),
        sa.Column("overleaf_link", sa.String(500), nullable=True),
        sa.Column("file_name", sa.String(500), nullable=True),
        sa.Column("file_path", sa.String(500), nullable=True),
        sa.Column("version", sa.String(20), server_default=sa.text("'v1.0'"), nullable=False),
        sa.Column("use_ai", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        # Paper status state machine (from D2 state diagram)
        sa.CheckConstraint(
            "status IN ("
            "'draft', 'awaiting_ai', 'completing_details', "
            "'pending_coordinator_approval', 'awaiting_assignment', "
            "'under_review', 'pending_final_decision', "
            "'accepted', 'rejected')",
            name="ck_papers_status",
        ),
    )
    op.create_index("idx_papers_lab", "papers", ["lab_id"])
    op.create_index("idx_papers_status", "papers", ["status"])

    # ------------------------------------------------------------------ #
    # 4. co_authors (normalized from frontend, Author-Reviewer doc)
    # ------------------------------------------------------------------ #
    op.create_table(
        "co_authors",
        sa.Column("co_author_id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("paper_id", UUID(as_uuid=True), sa.ForeignKey("papers.paper_id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
    )
    op.create_index("idx_co_authors_paper", "co_authors", ["paper_id"])

    # ------------------------------------------------------------------ #
    # 5. paper_reviewer_history (exclude old reviewers on resubmission)
    # ------------------------------------------------------------------ #
    op.create_table(
        "paper_reviewer_history",
        sa.Column("paper_id", UUID(as_uuid=True), sa.ForeignKey("papers.paper_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("reviewer_id", UUID(as_uuid=True), sa.ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("was_rejected", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("paper_reviewer_history")
    op.drop_index("idx_co_authors_paper", table_name="co_authors")
    op.drop_table("co_authors")
    op.drop_index("idx_papers_status", table_name="papers")
    op.drop_index("idx_papers_lab", table_name="papers")
    op.drop_table("papers")
    op.drop_table("paper_types")
    op.drop_table("venues")
