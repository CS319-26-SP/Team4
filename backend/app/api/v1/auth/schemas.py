import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------
class RegisterRequest(BaseModel):
    """Body for POST /auth/register. Always creates an AUTHOR account —
    role is NOT accepted from the client, so a user can't self-elevate."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str | None = Field(default=None, max_length=255)
    bilkent_id: str | None = Field(default=None, max_length=50)


class CoordinatorRegisterRequest(BaseModel):
    """Body for POST /auth/register-coordinator.

    Creates a lab_director user AND a Lab AND the LabDirector membership in
    a single transaction. Additional lab-description fields (research_area,
    team_size, website, notes) are accepted so the shape matches the
    welcome-page form, but only `lab_name` is persisted on the Lab row
    today. The rest are kept for the admin-approval flow later.
    """

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=255)

    # Coordinator profile
    title: str | None = Field(default=None, max_length=50)
    university: str | None = Field(default=None, max_length=255)
    department: str | None = Field(default=None, max_length=255)

    # Lab
    lab_name: str = Field(min_length=1, max_length=255)
    research_area: str | None = Field(default=None, max_length=255)
    team_size: str | None = Field(default=None, max_length=50)
    website: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=2000)


class LoginRequest(BaseModel):
    """Body for POST /auth/login."""

    email: EmailStr
    password: str


class VerifyEmailRequest(BaseModel):
    """Body for POST /auth/verify-email."""

    token: str


class ResendVerificationRequest(BaseModel):
    """Body for POST /auth/resend-verification."""

    email: EmailStr


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------
class LabMembershipResponse(BaseModel):
    """A single lab a user belongs to, flattened for /auth/me and TokenResponse."""

    lab_id: uuid.UUID
    name: str
    is_director: bool
    joined_at: datetime


class UserResponse(BaseModel):
    """Public user representation (no password).

    The old ``role`` string is gone — roles are derived: ``is_system_admin``
    for admins, and ``labs[].is_director`` for director status on each lab.
    Author/reviewer is per-paper, not per-user.
    """

    user_id: uuid.UUID
    email: str
    is_system_admin: bool = False
    is_active: bool
    is_email_verified: bool = False
    full_name: str | None = None
    bilkent_id: str | None = None
    created_at: datetime | None = None
    labs: list[LabMembershipResponse] = []

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    """Returned after successful login or register.

    The full user is embedded so clients can route on role without needing
    an extra /auth/me round-trip.
    """

    access_token: str
    token_type: str = "bearer"
    user: UserResponse | None = None


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


class MessageResponse(BaseModel):
    """Generic message envelope."""

    detail: str
