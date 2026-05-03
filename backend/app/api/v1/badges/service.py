import uuid
from datetime import datetime, timezone

from sqlalchemy import and_, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.assignment import Assignment
from app.models.badge import Badge, UserBadge
from app.models.evaluation import ReviewerEvaluation
from app.models.lab import Lab, LabMember
from app.models.paper import Paper
from app.models.review import Review
from app.models.user import User

from .schemas import (
    BadgeDefinition,
    BadgeHolder,
    BadgeRefreshResponse,
    EarnedBadge,
    LabLeaderboard,
    LeaderboardEntry,
    UserBadgesResponse,
)

# Must match the UUIDs seeded in migration 0011
_PAPER_MILL_ID     = uuid.UUID("a1b2c3d4-e5f6-7890-abcd-ef1234567890")
_GOLDEN_RATIO_ID   = uuid.UUID("b2c3d4e5-f6a7-8901-bcde-f12345678901")
_THE_SAGE_ID       = uuid.UUID("c3d4e5f6-a7b8-9012-cdef-123456789012")
_THE_GRIND_ID      = uuid.UUID("d4e5f6a7-b8c9-0123-defa-234567890123")
_THE_ATLAS_ID      = uuid.UUID("e5f6a7b8-c9d0-1234-efab-345678901234")

_ALL_COMPETITIVE_IDS = [
    _PAPER_MILL_ID,
    _GOLDEN_RATIO_ID,
    _THE_SAGE_ID,
    _THE_GRIND_ID,
    _THE_ATLAS_ID,
]


def _period_start() -> datetime:
    """First day 00:00 UTC of the month 3 calendar months ago (rolling 3-month window)."""
    now = datetime.now(timezone.utc)
    month = now.month - 3
    year = now.year
    if month <= 0:
        month += 12
        year -= 1
    return now.replace(year=year, month=month, day=1, hour=0, minute=0, second=0, microsecond=0)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

async def _get_member_ids(db: AsyncSession, lab_id: uuid.UUID) -> set[uuid.UUID]:
    """Return the set of user_ids belonging to this lab — the eligible pool for any badge."""
    q = await db.execute(select(LabMember.user_id).where(LabMember.lab_id == lab_id))
    return {row[0] for row in q.all()}


async def _get_display_names(
    db: AsyncSession, user_ids: set[uuid.UUID]
) -> dict[uuid.UUID, str]:
    """Map user_id → display name (full_name, falling back to email) for badge holder labels."""
    if not user_ids:
        return {}
    q = await db.execute(
        select(User.user_id, User.full_name, User.email).where(User.user_id.in_(user_ids))
    )
    return {row.user_id: (row.full_name or row.email) for row in q.all()}


async def _monthly_top_submitter(
    db: AsyncSession, lab_id: uuid.UUID, member_ids: set[uuid.UUID]
) -> tuple[list[uuid.UUID], int]:
    """Author(s) who submitted the most papers in the last 3 months."""
    if not member_ids:
        return [], 0
    month_start = _period_start()
    q = await db.execute(
        select(Paper).where(
            and_(Paper.lab_id == lab_id, Paper.submitted_at >= month_start)
        )
    )
    papers = q.scalars().all()

    counts: dict[uuid.UUID, int] = {}
    for p in papers:
        for author_id in p.author_ids:
            if author_id in member_ids:
                counts[author_id] = counts.get(author_id, 0) + 1

    if not counts:
        return [], 0
    max_count = max(counts.values())
    return [uid for uid, c in counts.items() if c == max_count], max_count


async def _highest_acceptance_rate(
    db: AsyncSession,
    lab_id: uuid.UUID,
    member_ids: set[uuid.UUID],
    min_papers: int = 3,
) -> tuple[list[uuid.UUID], float]:
    """Author(s) with the best acceptance rate (≥ min_papers submitted)."""
    if not member_ids:
        return [], 0.0
    q = await db.execute(
        select(Paper).where(
            and_(
                Paper.lab_id == lab_id,
                Paper.submitted_at.isnot(None),
                Paper.status.in_(
                    ["accepted", "rejected", "under_review", "in_review",
                     "revision_requested"]
                ),
            )
        )
    )
    papers = q.scalars().all()

    totals: dict[uuid.UUID, int] = {}
    accepted: dict[uuid.UUID, int] = {}
    for p in papers:
        for author_id in p.author_ids:
            if author_id in member_ids:
                totals[author_id] = totals.get(author_id, 0) + 1
                if p.status == "accepted":
                    accepted[author_id] = accepted.get(author_id, 0) + 1

    rates: dict[uuid.UUID, float] = {}
    for uid, total in totals.items():
        if total >= min_papers:
            rate = accepted.get(uid, 0) / total
            if rate > 0.0:
                rates[uid] = rate

    if not rates:
        return [], 0.0
    max_rate = max(rates.values())
    return [uid for uid, r in rates.items() if r == max_rate], max_rate


async def _highest_evaluation_score(
    db: AsyncSession,
    lab_id: uuid.UUID,
    member_ids: set[uuid.UUID],
    min_evaluations: int = 2,
) -> tuple[list[uuid.UUID], float]:
    """Reviewer(s) with the highest average author-evaluation score for this lab."""
    if not member_ids:
        return [], 0.0
    q = await db.execute(
        select(
            ReviewerEvaluation.reviewer_id,
            func.avg(ReviewerEvaluation.average_score).label("avg_score"),
        )
        .join(Paper, Paper.paper_id == ReviewerEvaluation.paper_id)
        .where(
            and_(
                ReviewerEvaluation.reviewer_id.in_(member_ids),
                Paper.lab_id == lab_id,
            )
        )
        .group_by(ReviewerEvaluation.reviewer_id)
        .having(func.count(ReviewerEvaluation.evaluation_id) >= min_evaluations)
    )
    rows = q.all()

    if not rows:
        return [], 0.0
    max_score = max(float(r.avg_score) for r in rows)
    winners = [r.reviewer_id for r in rows if float(r.avg_score) == max_score]
    return winners, max_score


async def _monthly_top_reviewer(
    db: AsyncSession, lab_id: uuid.UUID, member_ids: set[uuid.UUID]
) -> tuple[list[uuid.UUID], int]:
    """Reviewer(s) who submitted the most reviews in the last 3 months."""
    if not member_ids:
        return [], 0
    month_start = _period_start()
    q = await db.execute(
        select(
            Assignment.reviewer_id,
            func.count(Review.review_id).label("cnt"),
        )
        .join(Review, Review.assignment_id == Assignment.assignment_id)
        .join(Paper, Paper.paper_id == Assignment.paper_id)
        .where(
            and_(
                Paper.lab_id == lab_id,
                Review.submitted_at >= month_start,
                Assignment.reviewer_id.in_(member_ids),
            )
        )
        .group_by(Assignment.reviewer_id)
        .order_by(func.count(Review.review_id).desc())
    )
    rows = q.all()

    if not rows:
        return [], 0
    max_count = rows[0].cnt
    if max_count == 0:
        return [], 0
    return [r.reviewer_id for r in rows if r.cnt == max_count], max_count


async def _highest_workload(
    db: AsyncSession, lab_id: uuid.UUID, member_ids: set[uuid.UUID]
) -> tuple[list[uuid.UUID], int]:
    """Member(s) with the highest current_workload in this lab."""
    if not member_ids:
        return [], 0
    q = await db.execute(
        select(LabMember.user_id, LabMember.current_workload).where(
            and_(
                LabMember.lab_id == lab_id,
                LabMember.user_id.in_(member_ids),
                LabMember.current_workload > 0,
            )
        )
    )
    rows = q.all()

    if not rows:
        return [], 0
    max_workload = max(r.current_workload for r in rows)
    return [r.user_id for r in rows if r.current_workload == max_workload], max_workload


# ---------------------------------------------------------------------------
# Public service functions
# ---------------------------------------------------------------------------

async def get_badge_definitions(db: AsyncSession) -> list[BadgeDefinition]:
    """Return the seeded competitive badge catalog (name, icon, criteria text)."""
    q = await db.execute(
        select(Badge).where(Badge.badge_id.in_(_ALL_COMPETITIVE_IDS))
    )
    return [
        BadgeDefinition(
            badge_id=b.badge_id,
            name=b.name,
            description=b.description,
            icon=b.icon,
            criteria=b.criteria,
        )
        for b in q.scalars().all()
    ]


async def compute_lab_leaderboard(
    db: AsyncSession, lab_id: uuid.UUID
) -> LabLeaderboard:
    """Live badge computation for a lab — does not write to DB."""
    lab_q = await db.execute(select(Lab).where(Lab.lab_id == lab_id))
    lab = lab_q.scalar_one_or_none()
    if lab is None:
        raise ValueError(f"Lab {lab_id} not found")

    member_ids = await _get_member_ids(db, lab_id)

    submitter_winners, submitter_count = await _monthly_top_submitter(db, lab_id, member_ids)
    acceptance_winners, acceptance_rate = await _highest_acceptance_rate(db, lab_id, member_ids)
    sage_winners, sage_score         = await _highest_evaluation_score(db, lab_id, member_ids)
    grind_winners, grind_count       = await _monthly_top_reviewer(db, lab_id, member_ids)
    atlas_winners, atlas_workload    = await _highest_workload(db, lab_id, member_ids)

    # Fetch badge definitions in one query
    badge_q = await db.execute(
        select(Badge).where(Badge.badge_id.in_(_ALL_COMPETITIVE_IDS))
    )
    badge_defs: dict[uuid.UUID, Badge] = {b.badge_id: b for b in badge_q.scalars().all()}

    all_winner_ids: set[uuid.UUID] = set(
        submitter_winners + acceptance_winners + sage_winners
        + grind_winners + atlas_winners
    )
    display_names = await _get_display_names(db, all_winner_ids)

    def _holders(winner_ids: list[uuid.UUID]) -> list[BadgeHolder]:
        return [
            BadgeHolder(
                user_id=uid,
                display_name=display_names.get(uid, "Unknown"),
            )
            for uid in winner_ids
        ]

    def _def(bid: uuid.UUID) -> BadgeDefinition:
        b = badge_defs[bid]
        return BadgeDefinition(
            badge_id=b.badge_id,
            name=b.name,
            description=b.description,
            icon=b.icon,
            criteria=b.criteria,
        )

    entries = [
        LeaderboardEntry(
            badge=_def(_PAPER_MILL_ID),
            holders=_holders(submitter_winners),
            metric_value=(
                f"{submitter_count} paper(s) submitted in the last 3 months"
                if submitter_winners else "No submissions yet in the last 3 months"
            ),
        ),
        LeaderboardEntry(
            badge=_def(_GOLDEN_RATIO_ID),
            holders=_holders(acceptance_winners),
            metric_value=(
                f"{round(acceptance_rate * 100, 1)}% acceptance rate"
                if acceptance_winners else "No qualifying authors yet (min. 3 papers)"
            ),
        ),
        LeaderboardEntry(
            badge=_def(_THE_SAGE_ID),
            holders=_holders(sage_winners),
            metric_value=(
                f"{round(sage_score, 2)}/5.0 avg evaluation score"
                if sage_winners else "No evaluated reviewers yet (min. 2 evaluations)"
            ),
        ),
        LeaderboardEntry(
            badge=_def(_THE_GRIND_ID),
            holders=_holders(grind_winners),
            metric_value=(
                f"{grind_count} review(s) submitted in the last 3 months"
                if grind_winners else "No reviews submitted yet in the last 3 months"
            ),
        ),
        LeaderboardEntry(
            badge=_def(_THE_ATLAS_ID),
            holders=_holders(atlas_winners),
            metric_value=(
                f"{atlas_workload} active assignment(s)"
                if atlas_winners else "No active workload recorded"
            ),
        ),
    ]

    return LabLeaderboard(
        lab_id=lab_id,
        lab_name=lab.name,
        period_start=_period_start(),
        entries=entries,
    )


async def award_lab_badges(
    db: AsyncSession, lab_id: uuid.UUID
) -> BadgeRefreshResponse:
    """Compute winners and persist the results to user_badges."""
    member_ids = await _get_member_ids(db, lab_id)

    badge_winners: dict[uuid.UUID, list[uuid.UUID]] = {
        _PAPER_MILL_ID:   (await _monthly_top_submitter(db, lab_id, member_ids))[0],
        _GOLDEN_RATIO_ID: (await _highest_acceptance_rate(db, lab_id, member_ids))[0],
        _THE_SAGE_ID:     (await _highest_evaluation_score(db, lab_id, member_ids))[0],
        _THE_GRIND_ID:    (await _monthly_top_reviewer(db, lab_id, member_ids))[0],
        _THE_ATLAS_ID:    (await _highest_workload(db, lab_id, member_ids))[0],
    }

    awarded = 0
    revoked = 0

    for badge_id, winner_ids in badge_winners.items():
        # Current holders in DB for this (badge, lab) pair
        existing_q = await db.execute(
            select(UserBadge).where(
                and_(UserBadge.badge_id == badge_id, UserBadge.lab_id == lab_id)
            )
        )
        existing = existing_q.scalars().all()
        existing_holder_ids = {ub.user_id for ub in existing}
        new_holder_ids = set(winner_ids)

        for uid in existing_holder_ids - new_holder_ids:
            await db.execute(
                delete(UserBadge).where(
                    and_(
                        UserBadge.user_id == uid,
                        UserBadge.badge_id == badge_id,
                        UserBadge.lab_id == lab_id,
                    )
                )
            )
            revoked += 1

        for uid in new_holder_ids - existing_holder_ids:
            db.add(UserBadge(user_id=uid, badge_id=badge_id, lab_id=lab_id))
            awarded += 1

    await db.commit()
    return BadgeRefreshResponse(lab_id=lab_id, awarded=awarded, revoked=revoked)


async def get_user_competitive_badges_live(
    db: AsyncSession, user_id: uuid.UUID, lab_id: uuid.UUID
) -> list[Badge]:
    """Live-compute which competitive badges this user currently holds in a lab.

    Runs the same winner logic as the leaderboard but returns only the badges
    where user_id is among the current winners.  Nothing is written to the DB.
    """
    member_ids = await _get_member_ids(db, lab_id)

    badge_winners: dict[uuid.UUID, list[uuid.UUID]] = {
        _PAPER_MILL_ID:   (await _monthly_top_submitter(db, lab_id, member_ids))[0],
        _GOLDEN_RATIO_ID: (await _highest_acceptance_rate(db, lab_id, member_ids))[0],
        _THE_SAGE_ID:     (await _highest_evaluation_score(db, lab_id, member_ids))[0],
        _THE_GRIND_ID:    (await _monthly_top_reviewer(db, lab_id, member_ids))[0],
        _THE_ATLAS_ID:    (await _highest_workload(db, lab_id, member_ids))[0],
    }

    earned_ids = [bid for bid, winners in badge_winners.items() if user_id in winners]
    if not earned_ids:
        return []

    badge_q = await db.execute(
        select(Badge).where(Badge.badge_id.in_(earned_ids))
    )
    return list(badge_q.scalars().all())


async def get_user_badges(
    db: AsyncSession, user_id: uuid.UUID
) -> UserBadgesResponse:
    """Return all persisted badges a user currently holds."""
    q = await db.execute(
        select(UserBadge, Badge, Lab)
        .join(Badge, Badge.badge_id == UserBadge.badge_id)
        .join(Lab, Lab.lab_id == UserBadge.lab_id)
        .where(UserBadge.user_id == user_id)
        .order_by(UserBadge.awarded_at.desc())
    )
    rows = q.all()

    badges = [
        EarnedBadge(
            badge_id=row.UserBadge.badge_id,
            name=row.Badge.name,
            description=row.Badge.description,
            icon=row.Badge.icon,
            lab_id=row.UserBadge.lab_id,
            lab_name=row.Lab.name,
            awarded_at=row.UserBadge.awarded_at,
        )
        for row in rows
    ]
    return UserBadgesResponse(user_id=user_id, badges=badges)
