import uuid

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Session(Base):
    """ORM model representing a server-side session record for inactivity tracking.

    Although authentication is JWT-based, the platform also maintains a
    ``Session`` row per active token to enforce the 30-minute inactivity
    timeout required by the D1 specification. ``token`` mirrors the JWT
    string for lookup, ``expires_at`` stores the absolute expiry, and
    ``session_time`` records the configured idle window in minutes. Sessions
    cascade-delete with their owning user.
    """

    __tablename__ = "sessions"

    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False
    )
    token: Mapped[str] = mapped_column(String(500), unique=True, nullable=False)
    expires_at: Mapped[str] = mapped_column(DateTime(timezone=True), nullable=False)
    session_time: Mapped[int] = mapped_column(Integer, default=30)
    created_at: Mapped[str] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
