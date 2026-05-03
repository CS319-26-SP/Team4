import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Lab(Base):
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
    """Junction table: which users belong to which labs.

    Carries the per-lab reviewer/author data (expertise, workload, points).
    Directors are tracked in ``lab_directors`` and typically do not have a
    row here — if they do, the app layer keeps workload/point at 0.

    member_type: "member" (full author/reviewer) or "guest" (read-only, can
    only be co-authored onto papers by a real member).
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
    """Junction table: one director per lab."""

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
        if self.revoked:
            return False
        if self.expires_at is not None and self.expires_at <= datetime.now(timezone.utc):
            return False
        if self.max_uses is not None and self.uses_count >= self.max_uses:
            return False
        return True
