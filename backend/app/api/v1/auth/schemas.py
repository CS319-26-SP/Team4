from pydantic import BaseModel, EmailStr, Field

from app.models.user import UserRole


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------
class RegisterRequest(BaseModel):
    """Body for POST /auth/register."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=255)
    bilkent_id: str | None = Field(default=None, max_length=50)
    role: UserRole = UserRole.RESEARCHER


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

    id: int
    email: str
    full_name: str
    bilkent_id: str | None
    role: UserRole
    is_active: bool

    model_config = {"from_attributes": True}


class MessageResponse(BaseModel):
    """Generic message envelope."""

    detail: str
