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
    """Bundle the User ORM row with its lab memberships into a UserResponse.

    Performs a single joined query for lab data so that both the /login and
    /me endpoints can return a fully-populated response without an extra
    round-trip from the caller.

    Args:
        db: Async database session used to load lab memberships.
        user: Authenticated User ORM instance whose profile is being built.

    Returns:
        A UserResponse containing the user's public fields and a list of
        LabMembershipResponse objects for every lab the user belongs to.
    """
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
    """Create a new author account and send an email verification link.

    The user role is fixed server-side as a plain author — clients cannot
    supply or escalate a role. Lab directors must register through the
    separate /auth/register-coordinator endpoint instead.

    Args:
        body: Registration payload containing email, password, optional full
            name, and optional Bilkent ID.
        db: Injected async database session.

    Returns:
        A MessageResponse instructing the user to check their email.

    Raises:
        HTTPException 409: If a user with the supplied email already exists.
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
    """Submit a new lab creation request for system-admin review.

    No User, Lab, or LabDirector rows are created at this stage. A
    LabRequest record is persisted with status "pending", and a
    notification email is dispatched to the system administrators. Once an
    admin approves the request via the /admin endpoints, the User + Lab +
    LabDirector rows are inserted and a verification email is sent to the
    coordinator.

    Args:
        body: Coordinator registration payload including personal details,
            lab name, and optional metadata such as university, department,
            research area, team size, website, and notes.
        db: Injected async database session.

    Returns:
        A MessageResponse confirming the request was submitted.

    Raises:
        HTTPException 409: If a verified user already exists with that email.
        HTTPException 409: If a pending lab request already exists for that
            email.
        HTTPException 409: If a lab with the requested name already exists.
        HTTPException 409: If a pending lab request already exists for that
            lab name.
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
    """Authenticate a user with email and password and return a JWT.

    Verifies the supplied credentials against the database. If the account
    is deactivated the request is rejected even when the password is correct.
    Email verification is currently bypassed (see inline comment).

    Args:
        body: Login payload with email and password fields.
        db: Injected async database session.

    Returns:
        A TokenResponse containing the signed JWT access token, token type
        "bearer", and the authenticated user's full profile with lab
        memberships.

    Raises:
        HTTPException 401: If the email does not exist or the password is
            incorrect.
        HTTPException 403: If the account has been deactivated.
    """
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
    """Return the profile of the currently authenticated user, including lab memberships.

    Decodes the Bearer token via the ``get_current_user`` dependency and
    returns a fully-populated UserResponse so the client can render the
    correct dashboard without an additional API call.

    Args:
        current_user: User ORM instance resolved from the JWT Bearer token.
        db: Injected async database session used to load lab memberships.

    Returns:
        The authenticated user's UserResponse with all public fields and a
        list of LabMembershipResponse objects.

    Raises:
        HTTPException 401: If the token is missing, malformed, or expired.
        HTTPException 403: If the account is inactive.
    """
    return await _build_user_response(db, current_user)


@router.post("/logout", response_model=MessageResponse)
async def logout(current_user: User = Depends(get_current_user)):
    """Acknowledge a logout request for a stateless JWT session.

    Because JWTs are stateless there is no server-side token invalidation.
    The client is expected to discard the token from localStorage upon
    receiving this response. The endpoint exists so the frontend can issue
    a semantic logout request and display a confirmation message.

    Args:
        current_user: User ORM instance resolved from the JWT Bearer token,
            used only to confirm the request is authenticated.

    Returns:
        A MessageResponse confirming the logout was successful.

    Raises:
        HTTPException 401: If the token is missing, malformed, or expired.
    """
    return MessageResponse(detail="Successfully logged out")


@router.post("/verify-email", response_model=MessageResponse)
async def verify_email(body: VerifyEmailRequest, db: AsyncSession = Depends(get_db_session)):
    """Verify a user's email address using the token from the verification link.

    Looks up the user whose ``email_verification_token`` matches the
    supplied value, marks the account as verified, clears the token, and
    sends a welcome email. The token is single-use and invalidated on
    success.

    Args:
        body: Request body containing the opaque verification token from
            the emailed link.
        db: Injected async database session.

    Returns:
        A MessageResponse confirming successful verification.

    Raises:
        HTTPException 400: If no user is found with the given token, or if
            the token has already been consumed.
    """
    user = await service.verify_email(db, body.token)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification token",
        )
    return MessageResponse(detail="Email verified successfully. You can now log in.")


@router.post("/forgot-password", response_model=MessageResponse)
async def forgot_password(body: ForgotPasswordRequest, db: AsyncSession = Depends(get_db_session)):
    """Initiate the password-reset flow by emailing a reset link.

    Generates a time-limited reset token (1 hour), stores it on the user
    record, and dispatches a password-reset email. The response is always
    HTTP 200 with a generic message regardless of whether the email
    exists in the system, preventing account enumeration attacks.

    Args:
        body: Request body containing the email address of the account to
            reset.
        db: Injected async database session.

    Returns:
        A MessageResponse with a generic confirmation that does not reveal
        whether the email address is registered.
    """
    await service.forgot_password(db, body.email)
    return MessageResponse(detail="If an account with that email exists, a reset link has been sent.")


@router.post("/reset-password", response_model=MessageResponse)
async def reset_password(body: ResetPasswordRequest, db: AsyncSession = Depends(get_db_session)):
    """Reset a user's password using a valid token from the reset email.

    Validates the reset token, checks it has not expired, hashes the new
    password, clears the token fields, and sends a confirmation email.
    The token is invalidated immediately after a successful reset.

    Args:
        body: Request body containing the opaque reset token from the
            emailed link and the desired new password (8–128 characters).
        db: Injected async database session.

    Returns:
        A MessageResponse confirming the password was updated.

    Raises:
        HTTPException 400: If the token is invalid, not found, or has
            expired.
    """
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
    """Resend the email verification link for an unverified account.

    Generates a fresh verification token, replaces the existing one on the
    user record, and sends a new verification email. The response is always
    HTTP 200 with a generic message regardless of whether the email is
    registered or already verified, preventing account enumeration attacks.

    Args:
        body: Request body containing the email address of the unverified
            account.
        db: Injected async database session.

    Returns:
        A MessageResponse with a generic confirmation that does not reveal
        whether the address is registered or the account's verification
        state.
    """
    # Always return success to prevent email enumeration
    await service.resend_verification_email(db, body.email)
    return MessageResponse(detail="If an account with that email exists, a verification email has been sent.")
