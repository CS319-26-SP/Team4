import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.models.lab import LabDirector, LabMember
from app.models.user import User

from . import service
from .schemas import (
    BadgeDefinition,
    BadgeRefreshResponse,
    LabLeaderboard,
    UserBadgesResponse,
)

router = APIRouter()


@router.get("/definitions", response_model=list[BadgeDefinition])
async def get_badge_definitions(
    db: AsyncSession = Depends(get_db_session),
):
    """List all competitive badge definitions."""
    return await service.get_badge_definitions(db)


@router.get("/my-badges", response_model=UserBadgesResponse)
async def get_my_badges(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Return the authenticated user's currently held badges (from DB)."""
    return await service.get_user_badges(db, current_user.user_id)


@router.get("/leaderboard/{lab_id}", response_model=LabLeaderboard)
async def get_lab_leaderboard(
    lab_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Live-computed badge leaderboard for a lab.

    Visible to any lab member or system admin.
    """
    is_member = (
        await db.execute(
            select(LabMember.user_id).where(
                and_(
                    LabMember.user_id == current_user.user_id,
                    LabMember.lab_id == lab_id,
                )
            )
        )
    ).scalar() is not None

    if not is_member and not current_user.is_system_admin:
        raise HTTPException(status_code=403, detail="Not a member of this lab")

    try:
        return await service.compute_lab_leaderboard(db, lab_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/refresh/{lab_id}", response_model=BadgeRefreshResponse)
async def refresh_lab_badges(
    lab_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Recompute badge winners and persist them to the database.

    Only the lab director or a system admin may call this.
    """
    is_director = (
        await db.execute(
            select(LabDirector.lab_id).where(
                and_(
                    LabDirector.user_id == current_user.user_id,
                    LabDirector.lab_id == lab_id,
                )
            )
        )
    ).scalar() is not None

    if not is_director and not current_user.is_system_admin:
        raise HTTPException(
            status_code=403,
            detail="Only the lab director or a system admin can refresh badges",
        )

    return await service.award_lab_badges(db, lab_id)
