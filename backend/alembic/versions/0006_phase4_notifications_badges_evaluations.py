"""Phase 4-5: Add notifications, badges, user_badges, evaluation_questions, reviewer_evaluations + seed data

Revision ID: 0005_phase4
Revises: 0004_phase3
Create Date: 2026-04-10
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID


# revision identifiers, used by Alembic.
revision: str = "0006_phase4"
down_revision: Union[str, None] = "0005_profile_fields"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ------------------------------------------------------------------ #
    # 1. notifications
    # ------------------------------------------------------------------ #
    op.create_table(
        "notifications",
        sa.Column("notification_id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("recipient_id", UUID(as_uuid=True), sa.ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("type", sa.String(30), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("is_read", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("idx_notifications_recipient", "notifications", ["recipient_id"])

    # ------------------------------------------------------------------ #
    # 2. badges
    # ------------------------------------------------------------------ #
    op.create_table(
        "badges",
        sa.Column("badge_id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("icon", sa.String(100), nullable=True),
        sa.Column("criteria", JSONB(), nullable=True),
    )

    # ------------------------------------------------------------------ #
    # 3. user_badges (junction)
    # ------------------------------------------------------------------ #
    op.create_table(
        "user_badges",
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("badge_id", UUID(as_uuid=True), sa.ForeignKey("badges.badge_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("awarded_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )

    # ------------------------------------------------------------------ #
    # 4. evaluation_questions (reference table)
    # ------------------------------------------------------------------ #
    op.create_table(
        "evaluation_questions",
        sa.Column("question_id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("max_score", sa.Integer(), server_default=sa.text("5"), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False),
    )

    # Seed the 10 evaluation questions (from evaluate-reviewer.js in Author-Reviewer doc)
    op.execute("""
        INSERT INTO evaluation_questions (question_id, question_text, display_order) VALUES
        (gen_random_uuid(), 'Reviews pointed to specific, actionable problems in the paper.', 1),
        (gen_random_uuid(), 'Overall review was helpful and improved the quality of the work.', 2),
        (gen_random_uuid(), 'Reviewer communicated clearly and returned to my questions about the review.', 3),
        (gen_random_uuid(), 'Reviewer demonstrated expertise and understanding of the topic.', 4),
        (gen_random_uuid(), 'Feedback was constructive and professional in language.', 5),
        (gen_random_uuid(), 'Reviewer identified both strengths and weaknesses of the paper.', 6),
        (gen_random_uuid(), 'Suggested references were highly relevant and appropriate.', 7),
        (gen_random_uuid(), 'Review was completed within a reasonable timeframe.', 8),
        (gen_random_uuid(), 'Reviewer accurately interpreted the methodology and results.', 9),
        (gen_random_uuid(), 'Would request this reviewer again for future papers.', 10);
    """)

    # ------------------------------------------------------------------ #
    # 5. reviewer_evaluations (author evaluates reviewer)
    # ------------------------------------------------------------------ #
    op.create_table(
        "reviewer_evaluations",
        sa.Column("evaluation_id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("paper_id", UUID(as_uuid=True), sa.ForeignKey("papers.paper_id", ondelete="CASCADE"), nullable=False),
        sa.Column("reviewer_id", UUID(as_uuid=True), sa.ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_id", UUID(as_uuid=True), sa.ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("scores", ARRAY(sa.Integer()), nullable=False),
        sa.Column("average_score", sa.Float(), nullable=False),
        sa.Column("comments", sa.Text(), nullable=True),
        sa.Column("request_new_reviewer", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("idx_reviewer_evaluations_paper", "reviewer_evaluations", ["paper_id"])
    op.create_index("idx_reviewer_evaluations_reviewer", "reviewer_evaluations", ["reviewer_id"])


def downgrade() -> None:
    op.drop_index("idx_reviewer_evaluations_reviewer", table_name="reviewer_evaluations")
    op.drop_index("idx_reviewer_evaluations_paper", table_name="reviewer_evaluations")
    op.drop_table("reviewer_evaluations")
    op.drop_table("evaluation_questions")
    op.drop_table("user_badges")
    op.drop_table("badges")
    op.drop_index("idx_notifications_recipient", table_name="notifications")
    op.drop_table("notifications")
