import uuid

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ReviewTemplate(Base):
    """AI-predefined review template scoped to a paper type.

    Each template carries a ``criteria`` JSONB blob that describes the
    structured evaluation criteria the AI service uses when generating
    review comments for papers of the associated type.  A template with
    ``paper_type_id = NULL`` acts as a global fallback.

    Attributes:
        template_id: Primary key; auto-generated UUID v4.
        name: Human-readable name for the template (e.g.
            ``"Conference Paper Template"``).
        paper_type_id: Optional FK to ``paper_types.type_id``; when set,
            this template is used exclusively for papers of that type.
        criteria: JSONB object describing structured evaluation criteria
            consumed by the AI reviewer service.
    """

    __tablename__ = "review_templates"

    template_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    paper_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("paper_types.type_id"), nullable=True
    )
    criteria: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


class Review(Base):
    """A reviewer's completed evaluation of an assigned paper.

    There is a strict 1:1 relationship between a ``Review`` and its parent
    ``Assignment``, enforced at the database level by a ``UNIQUE`` constraint
    on ``assignment_id``.  A review row is created only after the reviewer
    submits their evaluation.

    Attributes:
        review_id: Primary key; auto-generated UUID v4.
        assignment_id: FK to ``assignments.assignment_id`` (unique);
            cascades on assignment deletion.
        score: Numeric score assigned by the reviewer.
        comments: Public comments visible to the paper authors.
        confidential_remarks: Internal remarks visible only to the lab
            director; not shared with authors.
        recommendation: Reviewer's editorial recommendation string (e.g.
            ``"accept"``, ``"major_revision"``, ``"reject"``).
        template_id: Optional FK to ``review_templates.template_id``
            indicating which template guided this review.
        evaluation_file_path: Server-side path to an uploaded evaluation
            attachment (e.g. an annotated PDF), if provided.
        submitted_at: UTC timestamp at which the reviewer submitted the
            review; ``None`` while the review is still a draft.
    """

    __tablename__ = "reviews"

    review_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assignments.assignment_id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidential_remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommendation: Mapped[str] = mapped_column(String(30), nullable=False)
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("review_templates.template_id"), nullable=True
    )
    evaluation_file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    submitted_at: Mapped[str | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:
        return f"<Review {self.review_id} assignment={self.assignment_id} score={self.score}>"
