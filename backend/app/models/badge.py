import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Badge(Base):
    """ORM model representing an achievement badge definition.

    Badges are platform-wide definitions that can be awarded to users by
    individual labs.  The ``criteria`` JSONB blob is interpreted by the
    application layer to determine when a badge should be automatically
    awarded (e.g. after a certain number of completed reviews).

    Attributes:
        badge_id: Primary key; auto-generated UUID v4.
        name: Human-readable badge name (max 100 characters).
        description: Optional longer description shown in the UI
            (max 500 characters).
        icon: Optional identifier or URL for the badge icon asset
            (max 100 characters).
        criteria: Optional JSONB object encoding the conditions that
            trigger automatic badge award.
    """

    __tablename__ = "badges"

    badge_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    icon: Mapped[str | None] = mapped_column(String(100), nullable=True)
    criteria: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


class UserBadge(Base):
    """Junction table recording badge awards scoped to a lab.

    The composite primary key ``(user_id, badge_id, lab_id)`` allows the
    same badge definition to be awarded to the same user independently by
    multiple labs.  This means a user can earn the same badge in each lab
    they are a member of without the rows conflicting.

    Attributes:
        user_id: Part of composite PK; FK to ``users.user_id``; cascades on
            user deletion.
        badge_id: Part of composite PK; FK to ``badges.badge_id``; cascades
            on badge deletion.
        lab_id: Part of composite PK; FK to ``labs.lab_id``; scopes the
            award to the awarding lab; cascades on lab deletion.
        awarded_at: UTC timestamp set by the database when the award row is
            inserted.
    """

    __tablename__ = "user_badges"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True
    )
    badge_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("badges.badge_id", ondelete="CASCADE"), primary_key=True
    )
    lab_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("labs.lab_id", ondelete="CASCADE"), primary_key=True
    )
    awarded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
