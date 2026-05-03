import uuid

from sqlalchemy import func, select, case, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.assignment import Assignment
from app.models.evaluation import ReviewerEvaluation
from app.models.lab import Lab, LabDirector, LabMember
from app.models.paper import CoAuthor, Paper
from app.models.review import Review
from app.models.user import User

from .schemas import (
    ActivityItem,
    AdminStats,
    DashboardStats,
    LabStats,
    PaperRow,
)

# Dashboard payloads combine data from several tables under active-lab scope.
# Some business rules are easier to express in Python after a few focused
# queries than as one deeply nested SQL statement.

# ---------------------------------------------------------------------------
# Personal stats
# ---------------------------------------------------------------------------
async def get_personal_stats(db: AsyncSession, user_id: uuid.UUID, lab_id: uuid.UUID) -> DashboardStats:
    """Aggregate the per-user counters for the personal dashboard, scoped to one lab.

    Computes the following metrics in a series of async DB queries:

    - **total_papers_authored** — papers where ``Paper.author_ids`` contains
      ``user_id`` within ``lab_id``.
    - **pending_assignments** — reviewer assignments where ``accepted IS NULL``.
    - **total_reviews_completed** / **avg_review_score** — submitted ``Review``
      rows linked to this reviewer's assignments in the lab.
    - **papers_in_review / accepted / rejected** — per-status counts of the
      user's authored papers.
    - **reviewer_points** — the ``LabMember.reviewer_point`` value for this
      (user, lab) pair, defaulting to ``0.0``.

    Lab scoping ensures the numbers in the header match the active lab context
    when a user belongs to multiple labs.

    Args:
        db: An active async SQLAlchemy session.
        user_id: The UUID of the user whose stats are being fetched.
        lab_id: The UUID of the currently active lab used as the scope filter.

    Returns:
        A ``DashboardStats`` Pydantic model populated with all per-user counters.
    """
    uid = user_id

    # Papers authored in this lab
    authored = await db.execute(
        select(func.count()).select_from(Paper).where(
            Paper.author_ids.any(uid), Paper.lab_id == lab_id
        )
    )
    total_authored = authored.scalar() or 0

    # Assignments as reviewer in this lab
    assignments_q = await db.execute(
        select(Assignment)
        .join(Paper, Paper.paper_id == Assignment.paper_id)
        .where(Assignment.reviewer_id == uid, Paper.lab_id == lab_id)
    )
    assignments = assignments_q.scalars().all()

    # These assignment IDs define the review work that counts toward this
    # dashboard view for the active lab.
    assignment_ids = [a.assignment_id for a in assignments]
    pending = sum(1 for a in assignments if a.accepted is None)

    # Reviews completed
    reviews_q = await db.execute(
        select(Review).where(Review.assignment_id.in_(assignment_ids)) if assignment_ids else select(Review).where(False)
    )
    reviews = reviews_q.scalars().all()
    total_reviewed = len(reviews)
    avg_score = sum(r.score for r in reviews) / total_reviewed if total_reviewed else 0.0

    # Paper statuses for this author in this lab
    papers_q = await db.execute(
        select(Paper).where(Paper.author_ids.any(uid), Paper.lab_id == lab_id)
    )
    papers = papers_q.scalars().all()
    in_review = sum(1 for p in papers if p.status in ("under_review", "in_review"))
    accepted = sum(1 for p in papers if p.status == "accepted")
    rejected = sum(1 for p in papers if p.status == "rejected")

    # Reviewer points for this specific lab
    points_q = await db.execute(
        select(func.coalesce(LabMember.reviewer_point, 0.0))
        .where(LabMember.user_id == uid, LabMember.lab_id == lab_id)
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
    db: AsyncSession, user_id: uuid.UUID, lab_id: uuid.UUID, limit: int = 10
) -> list[ActivityItem]:
    """Build a unified, reverse-chronological activity timeline for the user.

    Gathers events from four independent sources within the given lab:

    1. **Submissions** — papers authored by ``user_id`` in ``lab_id``, ordered
       by ``submitted_at`` / ``created_at``.
    2. **Assignments** — reviewer assignments directed to ``user_id`` for papers
       in ``lab_id``, annotated with acceptance status.
    3. **Reviews** — ``Review`` rows submitted by ``user_id`` for papers in
       ``lab_id``, ordered by ``submitted_at``.
    4. **Extension decisions** — assignments where an extension was requested
       by ``user_id`` and a decision (approved / declined) was recorded.

    All four lists are merged in-memory and sorted descending by ``timestamp``
    before the final ``limit`` is applied.

    Args:
        db: An active async SQLAlchemy session.
        user_id: The UUID of the user whose activity is being fetched.
        lab_id: The UUID of the currently active lab used as the scope filter.
        limit: Maximum number of activity items to return (default ``10``).

    Returns:
        A list of at most ``limit`` ``ActivityItem`` objects sorted newest-first.
    """
    # There is no persisted activity feed; the timeline is synthesized from
    # submissions, assignments, reviews, and extension decisions.
    activities: list[ActivityItem] = []

    # Fetch current user's name once
    user_q = await db.execute(select(User.full_name).where(User.user_id == user_id))
    user_name = user_q.scalar() or "Unknown"

    # Recent papers by this author in this lab
    papers_q = await db.execute(
        select(Paper)
        .where(Paper.author_ids.any(user_id), Paper.lab_id == lab_id)
        .order_by(Paper.created_at.desc())
        .limit(limit)
    )
    for p in papers_q.scalars().all():
        activities.append(
            ActivityItem(
                type="submission",
                title=p.title,
                timestamp=p.submitted_at or p.created_at,
                details=f"Submitted by {user_name}",
            )
        )

    # Recent assignments for this reviewer in this lab
    assign_q = await db.execute(
        select(Assignment)
        .join(Paper, Paper.paper_id == Assignment.paper_id)
        .where(Assignment.reviewer_id == user_id, Paper.lab_id == lab_id)
        .order_by(Assignment.created_at.desc())
        .limit(limit)
    )
    for a in assign_q.scalars().all():
        pq = await db.execute(
            select(Paper.title, Paper.author_ids).where(Paper.paper_id == a.paper_id)
        )
        row = pq.first()
        ptitle = row[0] if row else "Unknown paper"
        # Fetch author name (first author_id)
        author_name = "Unknown author"
        if row and row[1]:
            aq = await db.execute(select(User.full_name).where(User.user_id == row[1][0]))
            author_name = aq.scalar() or "Unknown author"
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
                details=f"Review request from {author_name} — {status_text}",
            )
        )

    # Recent reviews submitted by this reviewer in this lab
    assign_ids_q = await db.execute(
        select(Assignment.assignment_id)
        .join(Paper, Paper.paper_id == Assignment.paper_id)
        .where(Assignment.reviewer_id == user_id, Paper.lab_id == lab_id)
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
                select(Paper.title, Paper.author_ids).join(
                    Assignment, Assignment.paper_id == Paper.paper_id
                ).where(Assignment.assignment_id == rv.assignment_id)
            )
            row = pq.first()
            ptitle = row[0] if row else "Unknown paper"
            author_name = "Unknown author"
            if row and row[1]:
                aq = await db.execute(select(User.full_name).where(User.user_id == row[1][0]))
                author_name = aq.scalar() or "Unknown author"
            activities.append(
                ActivityItem(
                    type="review",
                    title=ptitle,
                    timestamp=rv.submitted_at,
                    details=f"Review submitted — Reviewer: {user_name}, Author: {author_name}",
                )
            )

    # Extension decisions for this reviewer in this lab
    ext_q = await db.execute(
        select(Assignment, Paper.title, User.full_name)
        .join(Paper, Paper.paper_id == Assignment.paper_id)
        .join(User, User.user_id == Assignment.assigned_by)
        .where(
            Assignment.reviewer_id == user_id,
            Paper.lab_id == lab_id,
            Assignment.extension_approved.isnot(None),
            Assignment.extension_decided_at.isnot(None),
        )
        .order_by(Assignment.extension_decided_at.desc())
        .limit(limit)
    )
    for a, ptitle, coordinator_name in ext_q.all():
        if a.extension_approved:
            activities.append(
                ActivityItem(
                    type="extension_accepted",
                    title=ptitle,
                    timestamp=a.extension_decided_at,
                    details=f"Your extension request was accepted by {coordinator_name}",
                )
            )
        else:
            activities.append(
                ActivityItem(
                    type="extension_declined",
                    title=ptitle,
                    timestamp=a.extension_decided_at,
                    details=f"Your extension request was declined by {coordinator_name}",
                )
            )

    # Sort all activities by timestamp desc
    activities.sort(key=lambda a: a.timestamp or "", reverse=True)
    return activities[:limit]


# ---------------------------------------------------------------------------
# Papers list
# ---------------------------------------------------------------------------
async def get_user_papers(db: AsyncSession, user_id: uuid.UUID, lab_id: uuid.UUID) -> list[PaperRow]:
    """Return every paper the user is involved in within this lab (author or reviewer).

    Two sets of papers are collected and returned together:

    - **Author papers** — any paper in ``lab_id`` where ``Paper.author_ids``
      contains ``user_id``.  Each row carries co-author count, completed/
      unevaluated review counts, and an ``all_reviews_done`` flag that gates
      the author's ability to evaluate reviewers.
    - **Reviewer papers** — papers assigned to ``user_id`` as a reviewer.
      When the same paper has multiple assignments (e.g. after a resubmit),
      the one with the highest-priority status is kept:
      ``in_progress > pending > completed > declined``.

    Guest lab members are excluded from the reviewer set and only receive
    their authored papers.

    The ``all_reviews_done`` flag considers only assignments created after the
    paper's latest ``submitted_at`` timestamp so that assignments from previous
    submission rounds do not interfere with the current round's evaluation gate.

    Args:
        db: An active async SQLAlchemy session.
        user_id: The UUID of the user whose papers are being fetched.
        lab_id: The UUID of the currently active lab used as the scope filter.

    Returns:
        A combined list of ``PaperRow`` objects, each tagged with ``role``
        (``"author"`` or ``"reviewer"``) and all relevant assignment/deadline
        metadata for reviewer rows.
    """
    rows: list[PaperRow] = []

    # Determine if this user is a guest in the lab — guests only see author papers
    member_row = (await db.execute(
        select(LabMember).where(LabMember.user_id == user_id, LabMember.lab_id == lab_id)
    )).scalar_one_or_none()
    is_guest = member_row is not None and member_row.member_type == "guest"

    # ── Author papers in this lab ──────────────────────────────────────────────
    papers_q = await db.execute(
        select(Paper)
        .where(Paper.author_ids.any(user_id), Paper.lab_id == lab_id)
        .order_by(Paper.created_at.desc())
    )
    author_papers = papers_q.scalars().all()

    # ── Reviewer papers (via assignments) in this lab — skipped for guests ─────
    # ── Reviewer papers (via assignments) in this lab — guests are excluded ──────
    best_assignment: dict[uuid.UUID, tuple[Assignment, str]] = {}
    reviewer_papers: dict[uuid.UUID, Paper] = {}
    if not is_guest:
        STATUS_PRIORITY = {"in_progress": 0, "pending": 1, "completed": 2, "declined": 3}
        assign_q = await db.execute(
            select(Assignment)
            .join(Paper, Paper.paper_id == Assignment.paper_id)
            .where(Assignment.reviewer_id == user_id, Paper.lab_id == lab_id)
        )
        for a in assign_q.scalars().all():
            has_review = (
                await db.execute(
                    select(func.count()).select_from(Review).where(Review.assignment_id == a.assignment_id)
                )
            ).scalar() or 0
            if a.accepted is None:
                status = "pending"
            elif a.accepted is False:
                status = "declined"
            elif has_review:
                status = "completed"
            else:
                status = "in_progress"

            existing = best_assignment.get(a.paper_id)
            if existing is None or STATUS_PRIORITY[status] < STATUS_PRIORITY[existing[1]]:
                best_assignment[a.paper_id] = (a, status)

        if best_assignment:
            rpq = await db.execute(
                select(Paper).where(Paper.paper_id.in_(list(best_assignment.keys())))
            )
            for p in rpq.scalars().all():
                reviewer_papers[p.paper_id] = p

    # ── Batch-fetch primary author names ──────────────────────────────────────
    primary_author_ids: set[uuid.UUID] = set()
    for p in author_papers:
        if p.author_ids:
            primary_author_ids.add(p.author_ids[0])
    for p in reviewer_papers.values():
        if p.author_ids:
            primary_author_ids.add(p.author_ids[0])

    author_name_map: dict[uuid.UUID, str] = {}
    if primary_author_ids:
        an_rows = (await db.execute(
            select(User.user_id, User.full_name, User.email)
            .where(User.user_id.in_(list(primary_author_ids)))
        )).all()
        for uid, full_name, email in an_rows:
            author_name_map[uid] = full_name or email or "Unknown"

    # ── Build author-role rows ─────────────────────────────────────────────────
    for p in author_papers:
        co_q = await db.execute(
            select(func.count()).select_from(CoAuthor).where(CoAuthor.paper_id == p.paper_id)
        )
        review_count_q = await db.execute(
            select(func.count())
            .select_from(Review)
            .join(Assignment, Assignment.assignment_id == Review.assignment_id)
            .where(Assignment.paper_id == p.paper_id)
        )
        completed_review_count = review_count_q.scalar() or 0

        # Only count unevaluated reviews from the current submission round —
        # reviewers whose round was superseded by a resubmit don't need to be
        # evaluated again. Evaluations from previous rounds (submitted_at <
        # paper.submitted_at) must NOT mark a reviewer as already-evaluated,
        # otherwise resubmits skip the evaluate step and surface
        # Published/Rejected prematurely.
        evaluated_filters = [
            ReviewerEvaluation.paper_id == p.paper_id,
            ReviewerEvaluation.author_id == user_id,
        ]
        if p.submitted_at is not None:
            evaluated_filters.append(ReviewerEvaluation.submitted_at >= p.submitted_at)
        unevaluated_filters = [
            Assignment.paper_id == p.paper_id,
            ~Assignment.reviewer_id.in_(
                select(ReviewerEvaluation.reviewer_id).where(*evaluated_filters)
            ),
        ]
        if p.submitted_at is not None:
            unevaluated_filters.append(Assignment.created_at >= p.submitted_at)

        unevaluated_q = await db.execute(
            select(func.count())
            .select_from(Review)
            .join(Assignment, Assignment.assignment_id == Review.assignment_id)
            .where(*unevaluated_filters)
        )
        unevaluated_review_count = unevaluated_q.scalar() or 0

        # Determine whether every non-declined reviewer has submitted their
        # review. Only count assignments from the *current* submission round
        # — anything created before paper.submitted_at belongs to a previous
        # round (e.g. before a resubmit) and must be ignored. Pending
        # (accepted IS NULL) assignments still block "complete" because the
        # reviewer might yet accept and submit.
        accepted_filters = [
            Assignment.paper_id == p.paper_id,
            Assignment.accepted == True,  # noqa: E712
        ]
        non_declined_filters = [
            Assignment.paper_id == p.paper_id,
            Assignment.accepted.isnot(False),  # IS NULL or IS TRUE
        ]
        review_filters = [Assignment.paper_id == p.paper_id]
        if p.submitted_at is not None:
            accepted_filters.append(Assignment.created_at >= p.submitted_at)
            non_declined_filters.append(Assignment.created_at >= p.submitted_at)
            review_filters.append(Assignment.created_at >= p.submitted_at)

        accepted_count = (
            await db.execute(select(func.count()).select_from(Assignment).where(*accepted_filters))
        ).scalar() or 0
        non_declined_count = (
            await db.execute(
                select(func.count()).select_from(Assignment).where(*non_declined_filters)
            )
        ).scalar() or 0

        # Recompute completed_review_count restricted to current round.
        current_round_review_count = (
            await db.execute(
                select(func.count())
                .select_from(Review)
                .join(Assignment, Assignment.assignment_id == Review.assignment_id)
                .where(*review_filters)
            )
        ).scalar() or 0

        # Require: at least one accepted reviewer, no pending reviewers, and
        # every non-declined reviewer has a submitted review.
        all_reviews_done = (
            accepted_count > 0
            and accepted_count == non_declined_count
            and current_round_review_count >= non_declined_count
        )

        primary_author_id = p.author_ids[0] if p.author_ids else None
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
                overleaf_link=p.overleaf_link,
                completed_review_count=completed_review_count,
                unevaluated_review_count=unevaluated_review_count,
                author_name=author_name_map.get(primary_author_id) if primary_author_id else None,
                venue_id=p.venue_id,
                feedback_file_name=p.feedback_file_name,
                all_reviews_done=all_reviews_done,
                short_description=p.short_description,
                subject_area=p.subject_area,
                keywords=p.keywords,
            )
        )

    # ── Build reviewer-role rows ───────────────────────────────────────────────
    for paper_id, (a, assignment_status) in best_assignment.items():
        p = reviewer_papers.get(paper_id)
        if not p:
            continue
        primary_author_id = p.author_ids[0] if p.author_ids else None
        rows.append(
            PaperRow(
                paper_id=p.paper_id,
                title=p.title,
                status=p.status,
                created_at=p.created_at,
                submitted_at=p.submitted_at,
                role="reviewer",
                version=p.version,
                overleaf_link=p.overleaf_link,
                assignment_id=a.assignment_id,
                assignment_status=assignment_status,
                deadline=a.deadline,
                extension_requested=a.extension_requested or False,
                extension_approved=a.extension_approved,
                extension_days=a.extension_days,
                extension_reason=a.extension_reason,
                is_force_assigned=a.is_force_assigned or False,
                author_name=author_name_map.get(primary_author_id) if primary_author_id else None,
            )
        )

    return rows


# ---------------------------------------------------------------------------
# Admin stats
# ---------------------------------------------------------------------------
async def get_admin_stats(db: AsyncSession) -> AdminStats:
    """Compute system-wide aggregate counters for the admin dashboard.

    Executes count queries against the ``users``, ``papers``, ``labs``, and
    ``reviews`` tables, plus an average of ``Review.score`` and a count of
    assignments that are still pending acceptance (``accepted IS NULL``).

    Args:
        db: An active async SQLAlchemy session.

    Returns:
        An ``AdminStats`` model containing ``total_users``, ``total_papers``,
        ``total_labs``, ``total_reviews``, ``active_assignments``, and
        ``avg_system_score`` (rounded to 2 decimal places, or ``0.0`` if no
        reviews exist yet).
    """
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
async def get_lab_stats(db: AsyncSession, user_id: uuid.UUID, lab_id: uuid.UUID) -> LabStats | None:
    """Return aggregated stats for the given lab, intended for the lab director's view.

    Computes:

    - **lab_name** — fetched from the ``labs`` table.
    - **lab_member_count** — number of ``LabMember`` rows for the lab.
    - **lab_papers** — total papers submitted to this lab.
    - **lab_reviews** — total ``Review`` rows linked to this lab's papers via
      ``Assignment``.
    - **lab_avg_score** — average ``Review.score`` across all reviews for this
      lab, rounded to 2 decimal places (``0.0`` if none exist).

    Args:
        db: An active async SQLAlchemy session.
        user_id: The UUID of the requesting user (reserved for future
            per-director filtering; currently unused in the query logic).
        lab_id: The UUID of the lab whose stats are being computed.

    Returns:
        A ``LabStats`` model, or ``None`` if no lab with ``lab_id`` exists.
    """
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
