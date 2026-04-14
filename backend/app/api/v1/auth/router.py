from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import service
from app.api.v1.auth.schemas import (
    CoordinatorRegisterRequest,
    LoginRequest,
    MessageResponse,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.models.user import User

router = APIRouter()


async def _build_user_response(db: AsyncSession, user: User) -> UserResponse:
    labs = await service.load_user_labs(db, user.user_id)
    return UserResponse(
        user_id=user.user_id,
        email=user.email,
        role=user.role,
        is_active=user.is_active,
        full_name=user.full_name,
        bilkent_id=user.bilkent_id,
        labs=labs,
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db_session)):
    """Create a new AUTHOR account and return a JWT.

    Role is pinned server-side — clients cannot self-elevate. Coordinators
    must use /auth/register-coordinator.
    """
    existing = await service.get_user_by_email(db, body.email)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists",
        )

    user = await service.create_user(
        db,
        email=body.email,
        password=body.password,
        full_name=body.full_name,
        bilkent_id=body.bilkent_id,
    )
    token = service.create_token_for_user(user)
    return TokenResponse(access_token=token, user=await _build_user_response(db, user))


@router.post(
    "/register-coordinator",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_coordinator(
    body: CoordinatorRegisterRequest,
    db: AsyncSession = Depends(get_db_session),
):
    """Create a LAB_DIRECTOR user and their lab in a single transaction."""
    if await service.get_user_by_email(db, body.email):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists",
        )
    if await service.get_lab_by_name(db, body.lab_name):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A lab with this name already exists",
        )

    user, _lab = await service.create_coordinator_with_lab(
        db,
        email=body.email,
        password=body.password,
        full_name=body.full_name,
        lab_name=body.lab_name,
    )
    token = service.create_token_for_user(user)
    return TokenResponse(access_token=token, user=await _build_user_response(db, user))


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db_session)):
    """Authenticate with email + password and receive a JWT."""
    user = await service.authenticate_user(db, body.email, body.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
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
