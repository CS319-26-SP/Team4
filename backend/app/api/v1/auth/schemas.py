import uuid

from pydantic import BaseModel, EmailStr, Field

from app.models.user import UserRole


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------
class RegisterRequest(BaseModel):
    """Body for POST /auth/register."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: UserRole = UserRole.AUTHOR
    full_name: str | None = Field(default=None, max_length=255)
    bilkent_id: str | None = Field(default=None, max_length=50)


class LoginRequest(BaseModel):
    """Body for POST /auth/login."""

    email: EmailStr
    password: str


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------
class TokenResponse(BaseModel):
    """Returned after successful login or register."""

    access_token: str
    token_type: str = "bearer"


class UserResponse(BaseModel):
    """Public user representation (no password)."""

    user_id: uuid.UUID
    email: str
    role: str
    is_active: bool
    full_name: str | None = None
    bilkent_id: str | None = None

    model_config = {"from_attributes": True}


class MessageResponse(BaseModel):
    """Generic message envelope."""

    detail: str
