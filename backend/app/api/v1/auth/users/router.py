from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field
from typing import Optional
from uuid import UUID

from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.core.security import hash_password, verify_password
from app.models.user import User
from app.models.lab import Lab, LabDirector, LabMember

router = APIRouter()


class UserOut(BaseModel):
    user_id: UUID
    email: str
    full_name: Optional[str] = None
    is_system_admin: bool = False
    bilkent_id: Optional[str] = None
    is_active: bool = True
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    bilkent_id: Optional[str] = None


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class MessageResponse(BaseModel):
    detail: str


@router.get("/me", response_model=UserOut)
async def get_profile(
    current_user: User = Depends(get_current_user),
):
    """Get the current user's profile."""
    return current_user


@router.patch("/me", response_model=UserOut)
async def update_profile(
    payload: UserUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Update the current user's profile."""
    if payload.full_name is not None:
        current_user.full_name = payload.full_name
    if payload.bilkent_id is not None:
        current_user.bilkent_id = payload.bilkent_id

    await db.commit()
    await db.refresh(current_user)
    return current_user


@router.delete("/me/labs/{lab_id}", status_code=status.HTTP_204_NO_CONTENT)
async def leave_lab(
    lab_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Remove the current user from a specific lab.

    Directors cannot leave their own lab — contact a system admin.
    """
    director_row = (
        await db.execute(
            select(LabDirector).where(
                LabDirector.lab_id == lab_id,
                LabDirector.user_id == current_user.user_id,
            )
        )
    ).scalar_one_or_none()
    if director_row:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Lab directors cannot leave their lab. Contact a system admin to transfer ownership.",
        )

    member_row = (
        await db.execute(
            select(LabMember).where(
                LabMember.lab_id == lab_id,
                LabMember.user_id == current_user.user_id,
            )
        )
    ).scalar_one_or_none()
    if member_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="You are not a member of this lab",
        )

    await db.delete(member_row)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/me/password", response_model=MessageResponse)
async def change_password(
    payload: PasswordChangeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Change the current user's password."""
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    current_user.password_hash = hash_password(payload.new_password)
    await db.commit()
    return MessageResponse(detail="Password updated successfully")


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Permanently delete the current user's account and all dependent data.

    For every lab where the caller is director, the entire lab is deleted —
    cascading to members, invitations, papers, and reviews. Memberships in
    other labs (where the caller is just a member) are removed individually.
    Finally the User row itself is deleted. This action cannot be undone.

    Args:
        current_user: User ORM instance resolved from the JWT Bearer token.
        db: Injected async database session.

    Returns:
        An empty 204 No Content response on success.

    Raises:
        HTTPException 401: If the token is missing, malformed, or expired.
    """
    # Delete all labs where this user is the director (cascades members + invitations)
    director_rows = (
        await db.execute(select(LabDirector).where(LabDirector.user_id == current_user.user_id))
    ).scalars().all()
    for ld in director_rows:
        lab = await db.get(Lab, ld.lab_id)
        if lab:
            await db.delete(lab)

    # Remove from any other labs where user is just a member
    await db.execute(delete(LabMember).where(LabMember.user_id == current_user.user_id))

    await db.delete(current_user)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/lab-members", response_model=list[UserOut])
async def get_lab_members(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Get all users who belong to the same lab as the current user."""
    from app.models.lab import LabMember
    # Find current user's lab
    lab_stmt = select(LabMember.lab_id).where(LabMember.user_id == current_user.user_id)
    lab_result = await db.execute(lab_stmt)
    lab_id = lab_result.scalar_one_or_none()

    if not lab_id:
        return []

    # Get non-guest users in that lab, excluding current_user
    stmt = (
        select(User)
        .join(LabMember, LabMember.user_id == User.user_id)
        .where(LabMember.lab_id == lab_id)
        .where(User.user_id != current_user.user_id)
        .where(LabMember.member_type != "guest")
    )
    result = await db.execute(stmt)
    return result.scalars().all()
