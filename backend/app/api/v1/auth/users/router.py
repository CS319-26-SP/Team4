from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from typing import Optional
from uuid import UUID

from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.models.user import User

router = APIRouter()


class UserOut(BaseModel):
    user_id: UUID
    email: str
    full_name: Optional[str] = None
    is_system_admin: bool = False
    department: Optional[str] = None
    bilkent_id: Optional[str] = None
    is_active: bool = True

    class Config:
        from_attributes = True


class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    department: Optional[str] = None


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
    if payload.department is not None:
        current_user.department = payload.department

    await db.commit()
    await db.refresh(current_user)
    return current_user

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
