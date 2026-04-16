import uuid

from sqlalchemy import func, select, case, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.assignment import Assignment
from app.models.lab import Lab, LabDirector, LabMember
from app.models.paper import CoAuthor, Paper
from app.models.review import Review
from app.models.user import User

from .schemas import (
    ActivityItem,
    AdminStats,
    BadgeInfo,
    DashboardStats,
    LabStats,
    PaperRow,
)


# ---------------------------------------------------------------------------
# Badge calculation
# ---------------------------------------------------------------------------
REVIEWER_BADGES = [
    (0,   "Newcomer",     1, "🔰", "#94a3b8"),
    (10,  "Contributor",  2, "🥉", "#cd7f32"),
    (25,  "Expert",       3, "🥈", "#a8a9ad"),
    (50,  "Master",       4, "🥇", "#ffd700"),
    (100, "Legend",        5, "💎", "#b9f2ff"),
]

AUTHOR_BADGES = [
    (0,  "Newcomer",              1, "🔰", "#94a3b8"),
    (3,  "Active Writer",         2, "✍️",  "#cd7f32"),
    (6,  "Prolific Author",       3, "📝", "#a8a9ad"),
    (11, "Distinguished Scholar", 4, "🎓", "#ffd700"),
    (20, "Academic Leader",       5, "🏆", "#b9f2ff"),
]


def compute_badge(role: str, points: float, paper_count: int) -> BadgeInfo:
    badges = REVIEWER_BADGES if role == "reviewer" else AUTHOR_BADGES
    metric = points if role == "reviewer" else paper_count

    current = badges[0]
    next_badge = badges[1] if len(badges) > 1 else None

    for i, b in enumerate(badges):
        if metric >= b[0]:
            current = b
            next_badge = badges[i + 1] if i + 1 < len(badges) else None

    # progress toward next level
    if next_badge:
        range_size = next_badge[0] - current[0]
        filled = metric - current[0]
        progress = min((filled / range_size) * 100, 100) if range_size > 0 else 100
    else:
        progress = 100.0

    return BadgeInfo(
        name=current[1],
        level=current[2],
        icon=current[3],
        color=current[4],
        next_level_name=next_badge[1] if next_badge else None,
        progress=round(progress, 1),
    )


# ---------------------------------------------------------------------------
# Personal stats
# ---------------------------------------------------------------------------
async def get_personal_stats(db: AsyncSession, user_id: uuid.UUID) -> DashboardStats:
    uid = user_id

    # Papers authored (user_id in author_ids array)
    authored = await db.execute(
        select(func.count()).select_from(Paper).where(Paper.author_ids.any(uid))
    )
    total_authored = authored.scalar() or 0

    # Assignments as reviewer
    assignments_q = await db.execute(
        select(Assignment).where(Assignment.reviewer_id == uid)
    )
    assignments = assignments_q.scalars().all()

    assignment_ids = [a.assignment_id for a in assignments]
    completed_ids = [a.assignment_id for a in assignments if a.accepted is True]
    pending = sum(1 for a in assignments if a.accepted is None)

    # Reviews completed
    reviews_q = await db.execute(
        select(Review).where(Review.assignment_id.in_(assignment_ids)) if assignment_ids else select(Review).where(False)
    )
    reviews = reviews_q.scalars().all()
    total_reviewed = len(reviews)
    avg_score = sum(r.score for r in reviews) / total_reviewed if total_reviewed else 0.0

    # Papers statuses for this author
    papers_q = await db.execute(
        select(Paper).where(Paper.author_ids.any(uid))
    )
    papers = papers_q.scalars().all()
    in_review = sum(1 for p in papers if p.status in ("under_review", "in_review"))
    accepted = sum(1 for p in papers if p.status == "accepted")
    rejected = sum(1 for p in papers if p.status == "rejected")

    # Reviewer points are now per-lab on lab_members; aggregate across all
    # labs the user belongs to for the personal dashboard header.
    points_q = await db.execute(
        select(func.coalesce(func.sum(LabMember.reviewer_point), 0.0))
        .where(LabMember.user_id == uid)
    )
    reviewer_points = float(points_q.scalar() or 0.0)

    return DashboardStats(
        total_papers_authored=total_authored,
        total_papers_reviewed=total_reviewed,
        avg_review_score=round(avg_score, 2),
        total_reviews_completed=total_reviewed,
        reviewer_points=reviewer_points,
        pending_assignments=pending,
        papers_in_review=in_review,
        accepted_papers=accepted,
        rejected_papers=rejected,
    )


# ---------------------------------------------------------------------------
# Recent activities
# ---------------------------------------------------------------------------
async def get_recent_activities(
    db: AsyncSession, user_id: uuid.UUID, limit: int = 10
) -> list[ActivityItem]:
    activities: list[ActivityItem] = []

    # Recent papers by this author
    papers_q = await db.execute(
        select(Paper)
        .where(Paper.author_ids.any(user_id))
        .order_by(Paper.created_at.desc())
        .limit(limit)
    )
    for p in papers_q.scalars().all():
        activities.append(
            ActivityItem(
                type="submission",
                title=p.title,
                timestamp=p.submitted_at or p.created_at,
                details=f"Paper {p.status} — {p.version}",
            )
        )

    # Recent assignments for this reviewer
    assign_q = await db.execute(
        select(Assignment)
        .where(Assignment.reviewer_id == user_id)
        .order_by(Assignment.created_at.desc())
        .limit(limit)
    )
    for a in assign_q.scalars().all():
        # fetch paper title
        pq = await db.execute(select(Paper.title).where(Paper.paper_id == a.paper_id))
        ptitle = pq.scalar() or "Unknown paper"
        status_text = (
            "Pending acceptance"
            if a.accepted is None
            else ("Accepted" if a.accepted else "Declined")
        )
        activities.append(
            ActivityItem(
                type="assignment",
                title=ptitle,
                timestamp=a.created_at,
                details=f"Review assignment — {status_text}",
            )
        )

    # Recent reviews submitted by this reviewer
    if activities:
        assign_ids_q = await db.execute(
            select(Assignment.assignment_id).where(Assignment.reviewer_id == user_id)
        )
        assign_ids = [r[0] for r in assign_ids_q.all()]
        if assign_ids:
            review_q = await db.execute(
                select(Review)
                .where(Review.assignment_id.in_(assign_ids))
                .order_by(Review.submitted_at.desc().nullslast())
                .limit(limit)
            )
            for rv in review_q.scalars().all():
                pq = await db.execute(
                    select(Paper.title).join(
                        Assignment, Assignment.paper_id == Paper.paper_id
                    ).where(Assignment.assignment_id == rv.assignment_id)
                )
                ptitle = pq.scalar() or "Unknown paper"
                activities.append(
                    ActivityItem(
                        type="review",
                        title=ptitle,
                        timestamp=rv.submitted_at,
                        details=f"Review submitted — Score: {rv.score}/5, {rv.recommendation}",
                    )
                )

    # Sort all activities by timestamp desc
    activities.sort(key=lambda a: a.timestamp or "", reverse=True)
    return activities[:limit]


# ---------------------------------------------------------------------------
# Papers list
# ---------------------------------------------------------------------------
async def get_user_papers(db: AsyncSession, user_id: uuid.UUID) -> list[PaperRow]:
    rows: list[PaperRow] = []

    # Papers as author
    papers_q = await db.execute(
        select(Paper).where(Paper.author_ids.any(user_id)).order_by(Paper.created_at.desc())
    )
    for p in papers_q.scalars().all():
        co_q = await db.execute(
            select(func.count()).select_from(CoAuthor).where(CoAuthor.paper_id == p.paper_id)
        )
        rows.append(
            PaperRow(
                paper_id=p.paper_id,
                title=p.title,
                status=p.status,
                created_at=p.created_at,
                submitted_at=p.submitted_at,
                role="author",
                version=p.version,
                co_author_count=co_q.scalar() or 0,
            )
        )

    # Papers as reviewer (via assignments)
    assign_q = await db.execute(
        select(Assignment).where(Assignment.reviewer_id == user_id)
    )
    for a in assign_q.scalars().all():
        pq = await db.execute(select(Paper).where(Paper.paper_id == a.paper_id))
        p = pq.scalar_one_or_none()
        if not p:
            continue
        # Get review score if exists
        rv_q = await db.execute(
            select(Review.score).where(Review.assignment_id == a.assignment_id)
        )
        score = rv_q.scalar()
        rows.append(
            PaperRow(
                paper_id=p.paper_id,
                title=p.title,
                status=p.status,
                created_at=p.created_at,
                submitted_at=p.submitted_at,
                role="reviewer",
                score=score,
                version=p.version,
            )
        )

    return rows


# ---------------------------------------------------------------------------
# Admin stats
# ---------------------------------------------------------------------------
async def get_admin_stats(db: AsyncSession) -> AdminStats:
    users_count = (await db.execute(select(func.count()).select_from(User))).scalar() or 0
    papers_count = (await db.execute(select(func.count()).select_from(Paper))).scalar() or 0
    labs_count = (await db.execute(select(func.count()).select_from(Lab))).scalar() or 0
    reviews_count = (await db.execute(select(func.count()).select_from(Review))).scalar() or 0
    active_assign = (
        await db.execute(
            select(func.count())
            .select_from(Assignment)
            .where(Assignment.accepted.is_(None))
        )
    ).scalar() or 0
    avg_q = (await db.execute(select(func.avg(Review.score)))).scalar()
    avg_score = round(float(avg_q), 2) if avg_q else 0.0

    return AdminStats(
        total_users=users_count,
        total_papers=papers_count,
        total_labs=labs_count,
        total_reviews=reviews_count,
        active_assignments=active_assign,
        avg_system_score=avg_score,
    )


# ---------------------------------------------------------------------------
# Lab director stats
# ---------------------------------------------------------------------------
async def get_lab_stats(db: AsyncSession, user_id: uuid.UUID) -> LabStats | None:
    # Find which lab this director manages
    dir_q = await db.execute(
        select(LabDirector.lab_id).where(LabDirector.user_id == user_id)
    )
    lab_id = dir_q.scalar()
    if not lab_id:
        return None

    lab_q = await db.execute(select(Lab.name).where(Lab.lab_id == lab_id))
    lab_name = lab_q.scalar() or "Unknown Lab"

    member_count = (
        await db.execute(
            select(func.count()).select_from(LabMember).where(LabMember.lab_id == lab_id)
        )
    ).scalar() or 0

    lab_papers = (
        await db.execute(
            select(func.count()).select_from(Paper).where(Paper.lab_id == lab_id)
        )
    ).scalar() or 0

    # Reviews connected to lab papers
    lab_reviews_q = await db.execute(
        select(func.count())
        .select_from(Review)
        .join(Assignment, Assignment.assignment_id == Review.assignment_id)
        .join(Paper, Paper.paper_id == Assignment.paper_id)
        .where(Paper.lab_id == lab_id)
    )
    lab_reviews = lab_reviews_q.scalar() or 0

    avg_q = await db.execute(
        select(func.avg(Review.score))
        .join(Assignment, Assignment.assignment_id == Review.assignment_id)
        .join(Paper, Paper.paper_id == Assignment.paper_id)
        .where(Paper.lab_id == lab_id)
    )
    avg = avg_q.scalar()
    lab_avg = round(float(avg), 2) if avg else 0.0

    return LabStats(
        lab_name=lab_name,
        lab_member_count=member_count,
        lab_papers=lab_papers,
        lab_reviews=lab_reviews,
        lab_avg_score=lab_avg,
    )
