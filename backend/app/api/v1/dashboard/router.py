from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.models.lab import Lab, LabDirector, LabMember
from app.models.user import User
from app.api.v1.labs.dependencies import get_active_lab
from app.api.v1.badges import service as badges_service

from . import service
from .schemas import CompetitiveBadge, DashboardResponse

router = APIRouter()


@router.get("", response_model=DashboardResponse)
async def get_dashboard(
    current_user: User = Depends(get_current_user),
    active_lab: Lab = Depends(get_active_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Aggregate and return the complete dashboard payload for the authenticated user.

    Combines personal stats (papers authored, reviews completed, reviewer
    points, pending assignments, paper statuses), earned competitive badges
    (computed live — not read from ``user_badges``), a recent-activity timeline,
    and the user's paper list — all scoped to the active lab supplied via the
    ``X-Lab-Id`` request header.

    Additional sections are conditionally populated:

    - ``admin_stats`` — system-wide counters, included only for system admins.
    - ``lab_stats``   — lab-level aggregates, included only for lab directors.

    The ``member_type`` field reflects the caller's role within the lab
    (e.g. ``"member"``, ``"guest"``, ``"coordinator"``).

    Args:
        current_user: The JWT-authenticated user making the request.
        active_lab: The lab resolved from the ``X-Lab-Id`` header; the caller
            must be a member of this lab.
        db: An active async SQLAlchemy session (injected by FastAPI).

    Returns:
        A ``DashboardResponse`` containing ``stats``, ``badges``,
        ``recent_activities``, ``papers``, ``admin_stats`` (or ``None``),
        ``lab_stats`` (or ``None``), and ``member_type``.
    """
    lab_id = active_lab.lab_id
    stats = await service.get_personal_stats(db, current_user.user_id, lab_id)

    earned = await badges_service.get_user_competitive_badges_live(db, current_user.user_id, lab_id)
    badges = [
        CompetitiveBadge(name=b.name, icon=b.icon, description=b.description)
        for b in earned
    ]

    activities = await service.get_recent_activities(db, current_user.user_id, lab_id)
    papers = await service.get_user_papers(db, current_user.user_id, lab_id)

    admin_stats = None
    lab_stats = None

    if current_user.is_system_admin:
        admin_stats = await service.get_admin_stats(db)

    is_director = (
        await db.execute(
            select(LabDirector.lab_id).where(
                LabDirector.user_id == current_user.user_id,
                LabDirector.lab_id == lab_id,
            )
        )
    ).scalar_one_or_none() is not None
    if is_director:
        lab_stats = await service.get_lab_stats(db, current_user.user_id, lab_id)

    member_row = (await db.execute(
        select(LabMember.member_type).where(
            LabMember.user_id == current_user.user_id,
            LabMember.lab_id == lab_id,
        )
    )).scalar_one_or_none()
    member_type = member_row or "member"

    return DashboardResponse(
        stats=stats,
        badges=badges,
        recent_activities=activities,
        papers=papers,
        admin_stats=admin_stats,
        lab_stats=lab_stats,
        member_type=member_type,
    )
