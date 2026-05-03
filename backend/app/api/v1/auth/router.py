from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import service
from app.api.v1.auth.schemas import (
    CoordinatorRegisterRequest,
    ForgotPasswordRequest,
    LoginRequest,
    MessageResponse,
    RegisterRequest,
    ResendVerificationRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserResponse,
    VerifyEmailRequest,
)
from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.models.user import User
from app.utils.email import send_lab_request_notification

router = APIRouter()


async def _build_user_response(db: AsyncSession, user: User) -> UserResponse:
    """Bundle the User row with the list of labs they belong to for /me and /login responses."""
    labs = await service.load_user_labs(db, user.user_id)
    return UserResponse(
        user_id=user.user_id,
        email=user.email,
        is_system_admin=user.is_system_admin,
        is_active=user.is_active,
        is_email_verified=user.is_email_verified,
        full_name=user.full_name,
        bilkent_id=user.bilkent_id,
        created_at=user.created_at,
        labs=labs,
    )


@router.post("/register", response_model=MessageResponse, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db_session)):
    """Create a new AUTHOR account and send a verification email.

    Role is pinned server-side — clients cannot self-elevate. Coordinators
    must use /auth/register-coordinator.
    """
    existing = await service.get_user_by_email(db, body.email)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists",
        )

    await service.create_user(
        db,
        email=body.email,
        password=body.password,
        full_name=body.full_name,
        bilkent_id=body.bilkent_id,
    )
    return MessageResponse(detail="Account created. Please check your email to verify your account.")


@router.post(
    "/register-coordinator",
    response_model=MessageResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_coordinator(
    body: CoordinatorRegisterRequest,
    db: AsyncSession = Depends(get_db_session),
):
    """Submit a pending lab request for system-admin approval.

    Nothing is created in users/labs until an admin approves the request
    via the /admin endpoints. On approval, the User + Lab + LabDirector
    rows are inserted and a verification email is sent to the coordinator.
    """
    if await service.get_user_by_email(db, body.email):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists",
        )
    if await service.has_pending_lab_request_for_email(db, body.email):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A lab request with this email is already pending admin review",
        )
    if await service.get_lab_by_name(db, body.lab_name):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A lab with this name already exists",
        )
    if await service.has_pending_lab_request_for_lab_name(db, body.lab_name):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A lab request with this name is already pending admin review",
        )

    await service.create_lab_request(
        db,
        email=body.email,
        password=body.password,
        full_name=body.full_name,
        lab_name=body.lab_name,
        title=body.title,
        university=body.university,
        department=body.department,
        research_area=body.research_area,
        team_size=body.team_size,
        website=body.website,
        notes=body.notes,
    )
    send_lab_request_notification(
        requester_name=body.full_name,
        requester_email=body.email,
        lab_name=body.lab_name,
        university=body.university,
        department=body.department,
        research_area=body.research_area,
        notes=body.notes,
    )
    return MessageResponse(
        detail=(
            "Lab request submitted. An administrator will review it shortly. "
            "You'll receive a verification email once your request is approved."
        )
    )


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db_session)):
    """Authenticate with email + password and receive a JWT."""
    user = await service.authenticate_user(db, body.email, body.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    # Email verification bypassed
    # if not user.is_email_verified:
    #     raise HTTPException(
    #         status_code=status.HTTP_403_FORBIDDEN,
    #         detail="Please verify your email before logging in",
    #     )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated",
        )
    token = service.create_token_for_user(user)
    return TokenResponse(access_token=token, user=await _build_user_response(db, user))


@router.get("/me", response_model=UserResponse)
async def get_me(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Return the profile of the currently authenticated user, with labs."""
    return await _build_user_response(db, current_user)


@router.post("/logout", response_model=MessageResponse)
async def logout(current_user: User = Depends(get_current_user)):
    """Placeholder logout (JWT is stateless -- client discards token)."""
    return MessageResponse(detail="Successfully logged out")


@router.post("/verify-email", response_model=MessageResponse)
async def verify_email(body: VerifyEmailRequest, db: AsyncSession = Depends(get_db_session)):
    """Verify a user's email using the token from the verification link."""
    user = await service.verify_email(db, body.token)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification token",
        )
    return MessageResponse(detail="Email verified successfully. You can now log in.")


@router.post("/forgot-password", response_model=MessageResponse)
async def forgot_password(body: ForgotPasswordRequest, db: AsyncSession = Depends(get_db_session)):
    """Send a password-reset link. Always returns 200 to prevent email enumeration."""
    await service.forgot_password(db, body.email)
    return MessageResponse(detail="If an account with that email exists, a reset link has been sent.")


@router.post("/reset-password", response_model=MessageResponse)
async def reset_password(body: ResetPasswordRequest, db: AsyncSession = Depends(get_db_session)):
    """Reset password using a valid token from the reset email."""
    success = await service.reset_password(db, body.token, body.new_password)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token",
        )
    return MessageResponse(detail="Password updated successfully. You can now log in.")


@router.post("/resend-verification", response_model=MessageResponse)
async def resend_verification(
    body: ResendVerificationRequest, db: AsyncSession = Depends(get_db_session)
):
    """Resend the verification email for an unverified account."""
    # Always return success to prevent email enumeration
    await service.resend_verification_email(db, body.email)
    return MessageResponse(detail="If an account with that email exists, a verification email has been sent.")
