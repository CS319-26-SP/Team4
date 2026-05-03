"""evaluation_questions: add lab_id + re-seed global defaults

Revision ID: 0026_evaluation_questions_lab_scope
Revises: 356d7f8954ef
Create Date: 2026-05-03
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision: str = "0026"
down_revision: Union[str, None] = "356d7f8954ef"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from sqlalchemy.engine.reflection import Inspector
    bind = op.get_bind()
    inspector = Inspector.from_engine(bind)
    existing_cols = [c["name"] for c in inspector.get_columns("evaluation_questions")]
    if "lab_id" not in existing_cols:
        op.add_column(
            "evaluation_questions",
            sa.Column("lab_id", UUID(as_uuid=True), sa.ForeignKey("labs.lab_id", ondelete="CASCADE"), nullable=True),
        )
    existing_indexes = [i["name"] for i in inspector.get_indexes("evaluation_questions")]
    if "idx_eval_questions_lab" not in existing_indexes:
        op.create_index("idx_eval_questions_lab", "evaluation_questions", ["lab_id"])

    # Re-seed 10 global defaults (lab_id = NULL) in case table is empty
    op.execute("""
        INSERT INTO evaluation_questions (question_id, question_text, max_score, display_order)
        SELECT gen_random_uuid(), q.text, 5, q.ord
        FROM (VALUES
            (1,  'Reviews pointed to specific, actionable problems in the paper.'),
            (2,  'Overall review was helpful and improved the quality of the work.'),
            (3,  'Reviewer communicated clearly and returned to my questions about the review.'),
            (4,  'Reviewer demonstrated expertise and understanding of the topic.'),
            (5,  'Feedback was constructive and professional in language.'),
            (6,  'Reviewer identified both strengths and weaknesses of the paper.'),
            (7,  'Suggested references were highly relevant and appropriate.'),
            (8,  'Review was completed within a reasonable timeframe.'),
            (9,  'Reviewer accurately interpreted the methodology and results.'),
            (10, 'Would request this reviewer again for future papers.')
        ) AS q(ord, text)
        WHERE NOT EXISTS (SELECT 1 FROM evaluation_questions WHERE lab_id IS NULL);
    """)


def downgrade() -> None:
    op.drop_index("idx_eval_questions_lab", table_name="evaluation_questions")
    op.drop_column("evaluation_questions", "lab_id")
