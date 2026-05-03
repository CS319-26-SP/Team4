import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Assignment(Base):
    """Reviewer-to-paper assignment record.

    Encodes the full D2 state-machine for a single review task.  The current
    state is derived from the combination of nullable Boolean columns rather
    than a stored enum, which avoids migration overhead when new states are
    added:

    - ``accepted IS NULL``  → **PendingAcceptance** (awaiting reviewer response)
    - ``accepted = TRUE``   → **InProgress** (reviewer accepted; no review yet)
      or **Completed** (a ``Review`` row exists for this assignment)
    - ``accepted = FALSE``  → **Declined** (reviewer refused the task)
    - ``extension_requested = TRUE``, ``extension_approved IS NULL``
      → **ExtensionRequested**
    - ``deadline < now()`` and ``accepted = TRUE`` and no ``Review`` row
      → **Overdue**

    ``paper_version`` is a snapshot of ``Paper.version`` at creation time so
    that historical assignments can be grouped by submission round even after
    the paper is re-submitted and its version is bumped forward.

    Attributes:
        assignment_id: Primary key; auto-generated UUID v4.
        paper_id: FK to ``papers.paper_id``; cascades on paper deletion.
        reviewer_id: FK to ``users.user_id`` of the assigned reviewer;
            cascades on user deletion.
        assigned_by: FK to ``users.user_id`` of the director who created the
            assignment; cascades on user deletion.
        deadline: Timezone-aware UTC deadline by which the review must be
            submitted.
        accepted: Tri-state acceptance flag (``None`` = pending,
            ``True`` = accepted, ``False`` = declined).
        decline_reason: Short categorised reason code when ``accepted`` is
            ``False``.
        decline_comments: Free-text elaboration of the decline reason.
        extension_requested: ``True`` when the reviewer has asked for more
            time.
        extension_reason: Short explanation provided by the reviewer when
            requesting an extension.
        extension_days: Number of additional days requested.
        extension_approved: Tri-state director decision on the extension
            request (``None`` = pending, ``True`` = approved,
            ``False`` = rejected).
        extension_decided_at: UTC timestamp of the director's extension
            decision.
        is_force_assigned: ``True`` when the director overrode the
            reviewer's workload limit to create this assignment.
        paper_version: Snapshot of ``Paper.version`` at the time this
            assignment was created; used to group assignments by submission
            round.
        created_at: UTC timestamp set by the database at row insertion.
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
