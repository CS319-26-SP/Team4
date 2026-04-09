"""Phase 3: Add assignments, review_templates, reviews

Revision ID: 0004_phase3
Revises: 0003_phase2
Create Date: 2026-04-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID


# revision identifiers, used by Alembic.
revision: str = "0004_phase3"
down_revision: Union[str, None] = "0003_phase2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ------------------------------------------------------------------ #
    # 1. assignments
    # ------------------------------------------------------------------ #
    op.create_table(
        "assignments",
        sa.Column("assignment_id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("paper_id", UUID(as_uuid=True), sa.ForeignKey("papers.paper_id", ondelete="CASCADE"), nullable=False),
        sa.Column("reviewer_id", UUID(as_uuid=True), sa.ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("assigned_by", UUID(as_uuid=True), sa.ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted", sa.Boolean(), nullable=True),
        sa.Column("decline_reason", sa.String(500), nullable=True),
        sa.Column("decline_comments", sa.Text(), nullable=True),
        # Deadline extension
        sa.Column("extension_requested", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("extension_reason", sa.String(500), nullable=True),
        sa.Column("extension_days", sa.Integer(), nullable=True),
        sa.Column("extension_approved", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("idx_assignments_paper", "assignments", ["paper_id"])
    op.create_index("idx_assignments_reviewer", "assignments", ["reviewer_id"])

    # ------------------------------------------------------------------ #
    # 2. review_templates (AI predefined templates per paper type)
    # ------------------------------------------------------------------ #
    op.create_table(
        "review_templates",
        sa.Column("template_id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("paper_type_id", UUID(as_uuid=True), sa.ForeignKey("paper_types.type_id"), nullable=True),
        sa.Column("criteria", JSONB(), nullable=True),
    )

    # ------------------------------------------------------------------ #
    # 3. reviews (1:1 with assignment via UNIQUE constraint)
    # ------------------------------------------------------------------ #
    op.create_table(
        "reviews",
        sa.Column("review_id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("assignment_id", UUID(as_uuid=True), sa.ForeignKey("assignments.assignment_id", ondelete="CASCADE"), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("comments", sa.Text(), nullable=True),
        sa.Column("confidential_remarks", sa.Text(), nullable=True),
        sa.Column("recommendation", sa.String(30), nullable=False),
        sa.Column("template_id", UUID(as_uuid=True), sa.ForeignKey("review_templates.template_id"), nullable=True),
        sa.Column("evaluation_file_path", sa.String(500), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        # Constraints
        sa.UniqueConstraint("assignment_id", name="uq_reviews_assignment_id"),
        sa.CheckConstraint("score >= 1 AND score <= 5", name="ck_reviews_score"),
        sa.CheckConstraint(
            "recommendation IN ('accept', 'weak_accept', 'borderline', 'weak_reject', 'reject')",
            name="ck_reviews_recommendation",
        ),
    )


def downgrade() -> None:
    op.drop_table("reviews")
    op.drop_table("review_templates")
    op.drop_index("idx_assignments_reviewer", table_name="assignments")
    op.drop_index("idx_assignments_paper", table_name="assignments")
    op.drop_table("assignments")
