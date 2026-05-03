import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class User(Base):
    """ORM model representing a registered user of the platform.

    A user's role is derived from supporting tables rather than an enum column:
    - ``is_system_admin = True`` grants platform-wide admin access.
    - A ``LabDirector`` row links the user to a lab as its director.
    - A ``LabMember`` row links the user to a lab as a regular member.

    Email verification is required before a user can log in for the first time.
    Password reset is handled via a short-lived token stored in
    ``password_reset_token`` together with its expiry timestamp.

    Attributes:
        user_id: Primary key; auto-generated UUID v4.
        email: Unique email address used for login and notifications.
        password_hash: bcrypt hash of the user's password.
        is_system_admin: When ``True`` the user has unrestricted system-admin
            access across all labs.
        is_active: When ``False`` the account is disabled; ``get_current_user``
            will reject JWTs belonging to inactive accounts.
        is_email_verified: Becomes ``True`` after the user follows the
            verification link sent to their inbox.
        email_verification_token: One-time token included in the verification
            email; cleared once the email is verified.
        password_reset_token: Short-lived token for the password-reset flow;
            ``None`` when no reset is in progress.
        password_reset_token_expires_at: UTC timestamp after which the reset
            token is considered expired.
        last_active: UTC timestamp of the user's most recent authenticated
            request; updated by the session middleware.
        full_name: Optional display name.
        bilkent_id: Optional institutional identifier.
        clearance_level: System-admin-only field controlling access to
            sensitive operations; ``None`` for regular users.
        session_timeout: Inactivity timeout in minutes (default 30);
            system-admin-only setting.
        ai_service_enabled: Whether the AI review service is available to this
            user; system-admin-only setting.
        created_at: UTC timestamp set by the database at row insertion.
    """

    __tablename__ = "users"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_system_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    email_verification_token: Mapped[str | None] = mapped_column(String(255), nullable=True)
    password_reset_token: Mapped[str | None] = mapped_column(String(255), nullable=True)
    password_reset_token_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_active: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    bilkent_id: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # SystemAdmin-only fields
    clearance_level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    session_timeout: Mapped[int | None] = mapped_column(Integer, nullable=True, default=30)
    ai_service_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True, default=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<User user_id={self.user_id} email={self.email!r}>"
