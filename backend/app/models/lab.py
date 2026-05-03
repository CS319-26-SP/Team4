import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Lab(Base):
    """ORM model representing a research lab on the platform.

    A lab is the primary organisational unit.  Papers, members, venues, and
    invitations are all scoped to a lab.  AI review settings are stored here
    so that each lab can configure its own provider, model, and credentials
    independently.

    Attributes:
        lab_id: Primary key; auto-generated UUID v4.
        name: Unique human-readable lab name.
        created_at: UTC timestamp set by the database at row insertion.
        max_review_count: Maximum number of concurrent active reviews a
            single reviewer in this lab may hold (default 7).
        university: Optional name of the host university.
        department: Optional name of the host department.
        research_area: Optional free-text description of the lab's research
            focus.
        website: Optional URL to the lab's public website.
        ai_provider: Identifier of the AI provider to use for automated
            reviews (e.g. ``"gemini"``, ``"ollama"``).
        ai_api_key: Encrypted or plain API key for the selected AI provider.
        ai_endpoint_url: Optional custom endpoint URL (required for
            self-hosted providers such as Ollama).
        ai_model_name: Model identifier passed to the AI provider
            (e.g. ``"gemini-1.5-pro"``).
        ai_effort: Effort / quality tier hint forwarded to the AI provider
            (e.g. ``"low"``, ``"medium"``, ``"high"``).
        ai_system_instructions: Optional free-text system prompt prepended to
            every AI review request for this lab.
    """

    __tablename__ = "labs"

    lab_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    created_at: Mapped[str] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    max_review_count: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    university: Mapped[str | None] = mapped_column(String(255), nullable=True)
    department: Mapped[str | None] = mapped_column(String(255), nullable=True)
    research_area: Mapped[str | None] = mapped_column(String(255), nullable=True)
    website: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ai_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ai_api_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_endpoint_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    ai_model_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ai_effort: Mapped[str | None] = mapped_column(String(16), nullable=True)
    ai_system_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)


class LabMember(Base):
    """Junction table recording which users belong to which labs.

    Carries per-lab reviewer metadata: expertise topics, current workload
    counter, accumulated reviewer points, and member type.

    Directors are tracked separately in ``lab_directors`` and typically do
    not have a row here.  If a director row does exist, the application layer
    keeps ``current_workload`` and ``reviewer_point`` at zero.

    ``member_type`` values:
    - ``"member"`` — full author/reviewer; can submit papers and be assigned
      reviews.
    - ``"guest"`` — read-only; can only be listed as a co-author on papers
      submitted by a real member.

    Attributes:
        user_id: Part of composite PK; FK to ``users.user_id``; cascades on
            user deletion.
        lab_id: Part of composite PK; FK to ``labs.lab_id``; cascades on lab
            deletion.
        joined_at: UTC timestamp set by the database when the row is
            inserted.
        expertise_topics: Optional list of free-text topic strings used by
            the reviewer-matching algorithm; stored as ``TEXT[]``.
        current_workload: Number of currently active (accepted, non-completed)
            review assignments held by this member in this lab.
        reviewer_point: Accumulated gamification points earned through
            completed reviews.
        member_type: Either ``"member"`` or ``"guest"``; controls what
            actions the user may take within the lab.
    """

    __tablename__ = "lab_members"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True
    )
    lab_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("labs.lab_id", ondelete="CASCADE"), primary_key=True
    )
    joined_at: Mapped[str] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expertise_topics: Mapped[list[str] | None] = mapped_column(ARRAY(Text), nullable=True)
    current_workload: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reviewer_point: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    member_type: Mapped[str] = mapped_column(String(16), default="member", nullable=False)


class LabDirector(Base):
    """Junction table recording the single director of each lab.

    The ``UNIQUE`` constraint on ``lab_id`` enforces the one-director-per-lab
    rule at the database level.  The composite primary key ``(user_id,
    lab_id)`` is retained for consistency with the rest of the junction
    tables, but ``lab_id`` is also a candidate key due to the unique
    constraint.

    Attributes:
        user_id: Part of composite PK; FK to ``users.user_id``; cascades on
            user deletion.
        lab_id: Part of composite PK (and unique); FK to ``labs.lab_id``;
            cascades on lab deletion.
        assigned_at: UTC timestamp set by the database when the director
            record is created.
    """

    __tablename__ = "lab_directors"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True
    )
    lab_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("labs.lab_id", ondelete="CASCADE"), nullable=False
    )
    assigned_at: Mapped[str] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("lab_id", name="uq_lab_directors_lab_id"),
    )


class LabInvitation(Base):
    """An invitation that grants a new user membership in a lab.

    An invitation is identified by a short human-typeable ``code`` (8 chars)
    and a long URL-safe ``token`` (64 chars) embedded in the invite link.
    Either can be used to look up the invitation.

    Validity is controlled by three independent gates checked in
    ``is_usable``:

    1. The invitation must not have been manually revoked.
    2. ``expires_at``, when set, must be in the future.
    3. ``uses_count`` must be below ``max_uses``, when a limit is configured.

    Attributes:
        id: Primary key; auto-generated UUID v4.
        lab_id: FK to ``labs.lab_id``; the lab the invitee will join;
            cascades on lab deletion.
        code: Short 8-character alphanumeric code for manual entry.
        token: 64-character URL-safe token embedded in the invite link.
        created_by: FK to ``users.user_id`` of the director who generated
            the invitation.
        created_at: UTC timestamp set by the database at row insertion.
        expires_at: Optional UTC expiry timestamp; ``None`` means the
            invitation never expires.
        max_uses: Optional upper bound on the number of times the invitation
            can be used; ``None`` means unlimited uses.
        uses_count: Running counter of successful redemptions.
        revoked: When ``True`` the invitation is permanently invalidated
            regardless of expiry or usage limits.
        member_type: The ``LabMember.member_type`` value (``"member"`` or
            ``"guest"``) assigned to users who redeem this invitation.
    """

    __tablename__ = "lab_invitations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    lab_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("labs.lab_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(8), unique=True, nullable=False)
    token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    max_uses: Mapped[int | None] = mapped_column(Integer, nullable=True)
    uses_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    member_type: Mapped[str] = mapped_column(String(16), default="member", nullable=False)

    @property
    def is_usable(self) -> bool:
        """Check whether this invitation can still be redeemed.

        An invitation is considered usable only when all three of the
        following conditions are satisfied:

        1. It has not been manually revoked (``revoked`` is ``False``).
        2. It has not expired — either ``expires_at`` is ``None`` or it is
           strictly after the current UTC time.
        3. It has not reached its usage limit — either ``max_uses`` is
           ``None`` or ``uses_count`` is strictly less than ``max_uses``.

        Returns:
            ``True`` if the invitation is valid and may be redeemed,
            ``False`` otherwise.
        """
        if self.revoked:
            return False
        if self.expires_at is not None and self.expires_at <= datetime.now(timezone.utc):
            return False
        if self.max_uses is not None and self.uses_count >= self.max_uses:
            return False
        return True
