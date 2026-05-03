import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Assignment(Base):
    """Reviewer-paper assignment. Review state (D2 state diagram) is derived from fields:

    - accepted IS NULL  → PendingAcceptance
    - accepted = TRUE   → InProgress (or Completed if review exists)
    - accepted = FALSE  → Declined
    - extension_requested = TRUE, extension_approved IS NULL → ExtensionRequested
    - deadline < now() and no review → Overdue
    """

    __tablename__ = "assignments"

    assignment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    paper_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("papers.paper_id", ondelete="CASCADE"), nullable=False
    )
    reviewer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False
    )
    assigned_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False
    )
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    decline_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    decline_comments: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Deadline extension
    extension_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    extension_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    extension_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    extension_approved: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    extension_decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_force_assigned: Mapped[bool] = mapped_column(Boolean, default=False)

    # Snapshot of Paper.version at creation time. Lets us group historical
    # assignments by submission round even after the paper is resubmitted
    # (which mutates Paper.version forward).
    paper_version: Mapped[str | None] = mapped_column(String(20), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<Assignment {self.assignment_id} paper={self.paper_id} reviewer={self.reviewer_id}>"
