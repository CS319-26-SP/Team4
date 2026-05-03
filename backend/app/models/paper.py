import uuid

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Paper(Base):
    """ORM model representing a research paper submission.

    A paper moves through a status lifecycle (e.g. ``draft`` → ``submitted``
    → ``under_review`` → ``accepted`` / ``rejected``) managed by the API
    layer.  The current version string (e.g. ``v1.0``) is bumped on each
    re-submission so that historical ``Assignment`` rows can be grouped by
    submission round via their snapshot ``paper_version`` field.

    ``author_ids`` is stored as a native PostgreSQL ``UUID[]`` array column
    rather than a join table, reflecting the design decision that author
    membership is an intrinsic property of the paper rather than a
    relationship that needs its own lifecycle.

    Attributes:
        paper_id: Primary key; auto-generated UUID v4.
        title: Full title of the paper (max 500 characters).
        short_description: Optional plain-text abstract or summary.
        author_ids: Ordered list of user UUIDs who are authors of this paper;
            stored as a PostgreSQL ``UUID[]`` array.
        status: Current workflow state of the paper (e.g. ``draft``,
            ``submitted``, ``under_review``, ``accepted``, ``rejected``).
        paper_type_id: Optional FK to ``paper_types.type_id``; determines
            which review template and checklist apply.
        venue_id: Optional FK to ``venues.venue_id`` where the paper will be
            or has been submitted.
        lab_id: FK to ``labs.lab_id``; the lab that owns this paper.
        subject_area: Free-text subject classification.
        keywords: Optional list of keyword strings stored as a
            PostgreSQL ``TEXT[]`` array.
        overleaf_link: Optional URL to the Overleaf project for AI review.
        file_name: Original file name of the uploaded manuscript PDF.
        file_path: Server-side storage path of the uploaded manuscript.
        feedback_file_name: Original file name of the feedback/marked-up PDF.
        feedback_file_path: Server-side storage path of the feedback PDF.
        version: Monotonically increasing version string (default ``v1.0``);
            incremented on each re-submission after rejection.
        use_ai: When ``True`` the Overleaf agent should analyse this paper
            and post comments back into the project.
        reference_findings: JSONB blob produced by the AI reference checker.
        empirical_check_results: JSONB blob produced by the AI empirical
            validity checker.
        submitted_at: UTC timestamp of the most recent formal submission.
        created_at: UTC timestamp set by the database at row insertion.
    """

    __tablename__ = "papers"

    paper_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    short_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    author_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="draft", nullable=False)
    paper_type_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("paper_types.type_id"), nullable=True
    )
    venue_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("venues.venue_id"), nullable=True
    )
    lab_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("labs.lab_id"), nullable=False
    )
    subject_area: Mapped[str | None] = mapped_column(String(255), nullable=True)
    keywords: Mapped[list[str] | None] = mapped_column(ARRAY(Text), nullable=True)
    overleaf_link: Mapped[str | None] = mapped_column(String(500), nullable=True)
    file_name: Mapped[str | None] = mapped_column(String(500), nullable=True)
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    feedback_file_name: Mapped[str | None] = mapped_column(String(500), nullable=True)
    feedback_file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    version: Mapped[str] = mapped_column(String(20), default="v1.0")
    use_ai: Mapped[bool] = mapped_column(Boolean, default=False)
    reference_findings: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    empirical_check_results: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    submitted_at: Mapped[str | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[str] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<Paper paper_id={self.paper_id} title={self.title!r} status={self.status}>"


class CoAuthor(Base):
    """Normalized co-author record attached to a paper.

    Stores the display name and contact email of an external co-author who
    does not necessarily have a ``User`` account on the platform.  Derived
    from the Author-Reviewer Requirements document.

    Attributes:
        co_author_id: Primary key; auto-generated UUID v4.
        paper_id: FK to ``papers.paper_id``; cascades on paper deletion.
        name: Full display name of the co-author.
        email: Contact email address of the co-author.
    """

    __tablename__ = "co_authors"

    co_author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    paper_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("papers.paper_id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)


class PaperReviewerHistory(Base):
    """Audit log of which reviewers have previously reviewed a paper.

    A row is written whenever a reviewer completes or declines a review.
    On re-submission after rejection, the system consults this table to
    exclude former reviewers from the new assignment pool, preventing the
    same reviewer from seeing a revised manuscript they already evaluated.

    Composite primary key ``(paper_id, reviewer_id)`` ensures at most one
    history entry per reviewer per paper.

    Attributes:
        paper_id: FK to ``papers.paper_id``; cascades on paper deletion.
        reviewer_id: FK to ``users.user_id``; cascades on user deletion.
        reviewed_at: UTC timestamp set by the database when the row is
            inserted.
        was_rejected: ``True`` if the paper was ultimately rejected during
            the review round in which this reviewer participated.
    """

    __tablename__ = "paper_reviewer_history"

    paper_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("papers.paper_id", ondelete="CASCADE"), primary_key=True
    )
    reviewer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True
    )
    reviewed_at: Mapped[str] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    was_rejected: Mapped[bool] = mapped_column(Boolean, default=False)
