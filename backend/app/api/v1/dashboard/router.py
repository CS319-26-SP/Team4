from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.models.lab import LabDirector
from app.models.user import User

from . import service
from .schemas import DashboardResponse

router = APIRouter()


@router.get("", response_model=DashboardResponse)
async def get_dashboard(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Return all dashboard data for the authenticated user.

    Sections returned depend on what the user is:
    - every authenticated user → personal stats, badge, papers, activities
    - director of some lab     → adds lab-wide stats for that lab
    - is_system_admin          → adds system-wide admin stats
    """
    stats = await service.get_personal_stats(db, current_user.user_id)
    # Every lab member is both author and reviewer per-paper; default the
    # dashboard badge to the reviewer track (points-based).
    badge = service.compute_badge(
        "reviewer",
        stats.reviewer_points,
        stats.total_papers_authored,
    )
    activities = await service.get_recent_activities(db, current_user.user_id)
    papers = await service.get_user_papers(db, current_user.user_id)

    admin_stats = None
    lab_stats = None

    if current_user.is_system_admin:
        admin_stats = await service.get_admin_stats(db)

    is_director = (
        await db.execute(
            select(LabDirector.lab_id).where(LabDirector.user_id == current_user.user_id)
        )
    ).scalar_one_or_none() is not None
    if is_director:
        lab_stats = await service.get_lab_stats(db, current_user.user_id)

    return DashboardResponse(
        stats=stats,
        badge=badge,
        recent_activities=activities,
        papers=papers,
        admin_stats=admin_stats,
        lab_stats=lab_stats,
    )
