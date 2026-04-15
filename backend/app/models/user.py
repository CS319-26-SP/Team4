import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class UserRole(str, enum.Enum):
    """Roles from D3 class diagram: Author, Reviewer, LabDirector, SystemAdmin."""

    AUTHOR = "author"
    REVIEWER = "reviewer"
    LAB_DIRECTOR = "lab_director"
    SYSTEM_ADMIN = "system_admin"


class User(Base):
    __tablename__ = "users"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    email_verification_token: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_active: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    bilkent_id: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Reviewer-only fields
    expertise_topics: Mapped[list[str] | None] = mapped_column(ARRAY(Text), nullable=True)
    current_workload: Mapped[int] = mapped_column(Integer, default=0)
    reviewer_point: Mapped[float] = mapped_column(Float, default=0.0)

    # SystemAdmin-only fields
    clearance_level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    session_timeout: Mapped[int | None] = mapped_column(Integer, nullable=True, default=30)
    ai_service_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True, default=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<User user_id={self.user_id} email={self.email!r} role={self.role}>"
