import uuid

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class EvaluationQuestion(Base):
    """ORM model defining a single evaluation question shown to authors.

    The catalogue of questions populates the post-review evaluation form an
    author fills out about a reviewer. Rows with ``lab_id = NULL`` represent
    the global default question set; rows scoped to a specific lab override
    or extend the defaults for that lab only. ``display_order`` controls UI
    ordering and ``max_score`` defines the upper bound of the Likert scale
    (default 5).
    """

    __tablename__ = "evaluation_questions"

    question_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    max_score: Mapped[int] = mapped_column(Integer, default=5)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False)
    lab_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("labs.lab_id", ondelete="CASCADE"), nullable=True, index=True
    )


class ReviewerEvaluation(Base):
    """ORM model storing an author's evaluation of a reviewer after review submission.

    Each row links a Paper to a (reviewer, author) pair and records the
    numeric scores (one entry per question in ``EvaluationQuestion``) plus the
    derived ``average_score`` used to drive reviewer-quality badges (e.g.
    "The Sage" leaderboard). Optional free-text ``comments`` and a
    ``request_new_reviewer`` flag let authors signal dissatisfaction so the
    director can intervene. Cascading deletes follow paper, reviewer, and
    author rows.
    """

    __tablename__ = "reviewer_evaluations"

    evaluation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    paper_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("papers.paper_id", ondelete="CASCADE"), nullable=False
    )
    reviewer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False
    )
    author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False
    )
    scores: Mapped[list[int]] = mapped_column(ARRAY(Integer), nullable=False)
    average_score: Mapped[float] = mapped_column(Float, nullable=False)
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    request_new_reviewer: Mapped[bool] = mapped_column(Boolean, default=False)
    submitted_at: Mapped[str | None] = mapped_column(DateTime(timezone=True), nullable=True)
