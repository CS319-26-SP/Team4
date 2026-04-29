import secrets
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import distinct, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.labs.schemas import (
    DirectorBrief,
    InvitationResponse,
    LabMemberResponse,
    LabPaperOut,
    LabResponse,
    MyLabResponse,
    ReviewerBrief,
)
from app.core.config import settings
from app.models.assignment import Assignment
from app.models.lab import Lab, LabDirector, LabInvitation, LabMember
from app.models.paper import Paper
from app.models.review import Review
from app.models.user import User
from app.utils.email import send_role_assigned_email


# Ambiguous characters (I, O, 0, 1) intentionally excluded for user-friendly codes.
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_CODE_LENGTH = 8
_MAX_CODE_RETRIES = 10


def _generate_code() -> str:
    return "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LENGTH))


def _generate_token() -> str:
    return secrets.token_urlsafe(24)


def _build_invite_url(token: str) -> str:
    base = settings.frontend_base_url.rstrip("/")
    return f"{base}/join?token={token}"


def _to_invitation_response(inv: LabInvitation) -> InvitationResponse:
    return InvitationResponse(
        id=inv.id,
        code=inv.code,
        token=inv.token,
        invite_url=_build_invite_url(inv.token),
        created_at=inv.created_at,
        expires_at=inv.expires_at,
        max_uses=inv.max_uses,
        uses_count=inv.uses_count,
        revoked=inv.revoked,
        is_usable=inv.is_usable,
    )


# ---------------------------------------------------------------------------
# Lab switching — list all labs a user belongs to
# ---------------------------------------------------------------------------
async def list_user_labs(
    db: AsyncSession, user_id: uuid.UUID
) -> list[MyLabResponse]:
    """Return every lab the user is a member of, with director flag.
    Used by the dashboard lab switcher."""
    stmt = (
        select(Lab, LabMember.joined_at, LabDirector.user_id)
        .join(LabMember, LabMember.lab_id == Lab.lab_id)
        .outerjoin(
            LabDirector,
            (LabDirector.lab_id == Lab.lab_id)
            & (LabDirector.user_id == user_id),
        )
        .where(LabMember.user_id == user_id)
        .order_by(LabMember.joined_at.asc())
    )
    rows = (await db.execute(stmt)).all()
    return [
        MyLabResponse(
            lab_id=lab.lab_id,
            name=lab.name,
            is_director=director_uid is not None,
            joined_at=joined_at,
        )
        for lab, joined_at, director_uid in rows
    ]


# ---------------------------------------------------------------------------
# Lab overview / members / stats
# ---------------------------------------------------------------------------
async def get_lab_overview(db: AsyncSession, lab: Lab) -> LabResponse:
    member_count = await _count_members(db, lab.lab_id)

    director_stmt = (
        select(User)
        .join(LabDirector, LabDirector.user_id == User.user_id)
        .where(LabDirector.lab_id == lab.lab_id)
    )
    director_user = (await db.execute(director_stmt)).scalar_one_or_none()
    director = (
        DirectorBrief(
            user_id=director_user.user_id,
            full_name=director_user.full_name,
            email=director_user.email,
        )
        if director_user
        else None
    )

    return LabResponse(
        lab_id=lab.lab_id,
        name=lab.name,
        created_at=lab.created_at,
        member_count=member_count,
        director=director,
    )


async def compute_user_workloads(
    db: AsyncSession, user_ids: set[uuid.UUID], lab_id: uuid.UUID
) -> dict[uuid.UUID, int]:
    """Compute workload scores for a set of users, scoped to a specific lab.

    Rules:
    - Reviewer with active assignment (accepted, review not yet submitted):
        • 2 pts base
        • 3 pts if deadline is within 7 days (or already past)
        • Back to 2 pts if the coordinator approved an extension
    - Author whose paper has at least one active assignment: 1 pt per paper
    """
    if not user_ids:
        return {}

    now = datetime.now(timezone.utc)
    week = timedelta(days=7)

    # Query 1: reviewer workload — scoped to this lab
    reviewer_rows = (
        await db.execute(
            select(Assignment)
            .join(Paper, Paper.paper_id == Assignment.paper_id)
            .outerjoin(Review, Review.assignment_id == Assignment.assignment_id)
            .where(
                Assignment.reviewer_id.in_(user_ids),
                Paper.lab_id == lab_id,
                Assignment.accepted == True,   # noqa: E712
                Review.submitted_at.is_(None),
            )
        )
    ).scalars().all()

    workloads: dict[uuid.UUID, int] = defaultdict(int)

    for assignment in reviewer_rows:
        if assignment.extension_approved is True:
            pts = 2
        else:
            dl = assignment.deadline
            if dl is not None:
                if hasattr(dl, "tzinfo") and dl.tzinfo is None:
                    dl = dl.replace(tzinfo=timezone.utc)
                pts = 3 if (dl - now) <= week else 2
            else:
                pts = 2
        workloads[assignment.reviewer_id] += pts

    # Query 2: author workload — scoped to this lab
    active_paper_rows = (
        await db.execute(
            select(Paper.paper_id, Paper.author_ids)
            .join(Assignment, Assignment.paper_id == Paper.paper_id)
            .outerjoin(Review, Review.assignment_id == Assignment.assignment_id)
            .where(
                Paper.lab_id == lab_id,
                Assignment.accepted == True,   # noqa: E712
                Review.submitted_at.is_(None),
            )
            .distinct()
        )
    ).all()

    author_active_papers: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    for paper_id, author_ids in active_paper_rows:
        for author_id in (author_ids or []):
            if author_id in user_ids:
                author_active_papers[author_id].add(paper_id)

    for author_id, paper_set in author_active_papers.items():
        workloads[author_id] += len(paper_set)

    return dict(workloads)


async def list_lab_members(db: AsyncSession, lab_id: uuid.UUID) -> list[LabMemberResponse]:
    # Collect member user_ids first so we can compute global workloads
    member_id_rows = (
        await db.execute(select(LabMember.user_id).where(LabMember.lab_id == lab_id))
    ).scalars().all()
    member_ids = set(member_id_rows)
    workloads = await compute_user_workloads(db, member_ids, lab_id)

    stmt = (
        select(User, LabMember, LabDirector.user_id.label("director_uid"))
        .join(LabMember, LabMember.user_id == User.user_id)
        .outerjoin(
            LabDirector,
            (LabDirector.lab_id == LabMember.lab_id)
            & (LabDirector.user_id == User.user_id),
        )
        .where(LabMember.lab_id == lab_id)
        .order_by(LabMember.joined_at.asc())
    )
    rows = (await db.execute(stmt)).all()

    result: list[LabMemberResponse] = []
    for user, lab_member, director_uid in rows:
        wl = workloads.get(user.user_id, 0)
        lab_member.current_workload = wl
        result.append(
            LabMemberResponse(
                user_id=user.user_id,
                full_name=user.full_name,
                email=user.email,
                is_director=director_uid is not None,
                joined_at=lab_member.joined_at,
                current_workload=wl,
            )
        )

    await db.commit()
    return result


async def get_lab_stats(db: AsyncSession, lab_id: uuid.UUID) -> dict:
    member_count = await _count_members(db, lab_id)
    active_invitations = await _count_active_invitations(db, lab_id)

    # Submitted papers: have a submitted_at timestamp (excludes drafts)
    total_papers = (
        await db.execute(
            select(func.count())
            .select_from(Paper)
            .where(Paper.lab_id == lab_id, Paper.submitted_at.isnot(None))
        )
    ).scalar() or 0

    # Papers in review: distinct papers with at least one accepted assignment
    # that hasn't had a review submitted yet (excludes review-done papers).
    papers_in_review = (
        await db.execute(
            select(func.count(distinct(Assignment.paper_id)))
            .outerjoin(Review, Review.assignment_id == Assignment.assignment_id)
            .join(Paper, Paper.paper_id == Assignment.paper_id)
            .where(
                Paper.lab_id == lab_id,
                Assignment.accepted == True,  # noqa: E712
                Review.submitted_at.is_(None),
            )
        )
    ).scalar() or 0

    # Reviews submitted on or before the assignment deadline
    on_time_reviews = (
        await db.execute(
            select(func.count())
            .select_from(Review)
            .join(Assignment, Assignment.assignment_id == Review.assignment_id)
            .join(Paper, Paper.paper_id == Assignment.paper_id)
            .where(
                Paper.lab_id == lab_id,
                Review.submitted_at.isnot(None),
                Review.submitted_at <= Assignment.deadline,
            )
        )
    ).scalar() or 0

    return {
        "member_count": member_count,
        "pending_reviews": papers_in_review,
        "total_papers": total_papers,
        "active_invitations": active_invitations,
        "on_time_reviews": on_time_reviews,
    }


# ---------------------------------------------------------------------------
# Lab papers with enriched assignment status
# ---------------------------------------------------------------------------

def _derive_reviewer_status(a: Assignment, has_review: bool = False) -> str:
    if a.accepted is None:
        if a.extension_requested and a.extension_approved is None:
            return "extension_requested"
        return "pending_acceptance"
    if a.accepted is False:
        return "declined"
    if a.extension_requested and a.extension_approved is None:
        return "extension_requested"
    if has_review:
        return "review_done"
    return "in_review"


def _compute_paper_display_status(
    paper: Paper,
    assignments_with_names: list[tuple],
    reviewed_assignment_ids: set | None = None,
) -> tuple:
    """Return (display_status, decline_info, extension_days, extension_reason, reviewer_name, reviewer_id, assignment_id).

    Priority order:
    1. Paper accepted/rejected → show final state
    2. All active assignments have submitted reviews → review_done
    3. Any accepted assignment with pending extension → extension_requested
    4. Any accepted assignment → in_review
    5. Any pending assignment (not yet responded) → pending_acceptance
    6. All assignments declined → declined (most recent decliner info)
    7. No assignments → awaiting_assignment
    """
    if paper.status in ("accepted", "rejected"):
        return paper.status, None, None, None, None, None, None

    if not assignments_with_names:
        return "awaiting_assignment", None, None, None, None, None, None

    active = [(a, n) for a, n in assignments_with_names if a.accepted is True]
    if active:
        # All active reviewers have submitted → review is done
        if reviewed_assignment_ids is not None and all(
            a.assignment_id in reviewed_assignment_ids for a, _ in active
        ):
            a, name = active[0]
            return "review_done", None, None, None, name, a.reviewer_id, a.assignment_id

        # Check all active reviewers for any pending extension
        for a, name in active:
            if a.extension_requested and a.extension_approved is None:
                return "extension_requested", None, a.extension_days, a.extension_reason, name, a.reviewer_id, a.assignment_id

        a, name = active[0]
        return "in_review", None, None, None, name, a.reviewer_id, a.assignment_id

    pending = [(a, n) for a, n in assignments_with_names if a.accepted is None]
    if pending:
        for a, name in pending:
            if a.extension_requested and a.extension_approved is None:
                return "extension_requested", None, a.extension_days, a.extension_reason, name, a.reviewer_id, a.assignment_id
        a, name = pending[0]
        return "pending_acceptance", None, None, None, name, a.reviewer_id, a.assignment_id

    # All declined — most recent first (already ordered by created_at desc)
    a, name = assignments_with_names[0]
    decline_info = f"{name}: {a.decline_reason}" if a.decline_reason else (name or "Unknown")
    return "declined", decline_info, None, None, name, a.reviewer_id, a.assignment_id


async def get_lab_papers_detailed(
    db: AsyncSession, lab_id: uuid.UUID
) -> list[LabPaperOut]:
    papers_q = await db.execute(
        select(Paper).where(Paper.lab_id == lab_id).order_by(Paper.created_at.desc())
    )
    papers = papers_q.scalars().all()
    if not papers:
        return []

    paper_ids = [p.paper_id for p in papers]

    # Collect all author_ids across papers so we can batch-fetch names
    all_author_ids: list[uuid.UUID] = []
    for p in papers:
        if p.author_ids:
            all_author_ids.extend(p.author_ids)
    author_names: dict[uuid.UUID, str] = {}
    if all_author_ids:
        author_rows = await db.execute(
            select(User.user_id, User.full_name, User.email)
            .where(User.user_id.in_(list(set(all_author_ids))))
        )
        for uid, full_name, email in author_rows.all():
            author_names[uid] = full_name or email

    # Fetch all assignments for these papers with reviewer display names
    assignments_q = await db.execute(
        select(Assignment, User.full_name, User.email)
        .outerjoin(User, User.user_id == Assignment.reviewer_id)
        .where(Assignment.paper_id.in_(paper_ids))
        .order_by(Assignment.created_at.desc())
    )
    by_paper: dict[uuid.UUID, list] = defaultdict(list)
    for a, full_name, email in assignments_q.all():
        by_paper[a.paper_id].append((a, full_name or email))

    # Fetch assignment_ids that have a submitted review
    all_assignment_ids = [a.assignment_id for asmts in by_paper.values() for a, _ in asmts]
    reviewed_assignment_ids: set[uuid.UUID] = set()
    if all_assignment_ids:
        reviews_q = await db.execute(
            select(Review.assignment_id).where(Review.assignment_id.in_(all_assignment_ids))
        )
        reviewed_assignment_ids = {row[0] for row in reviews_q.all()}

    rows: list[LabPaperOut] = []
    for p in papers:
        paper_assignments = by_paper.get(p.paper_id, [])
        display_status, decline_info, extension_days, extension_reason, reviewer_name, reviewer_id, assignment_id = (
            _compute_paper_display_status(p, paper_assignments, reviewed_assignment_ids)
        )
        reviewers = [
            ReviewerBrief(
                reviewer_id=a.reviewer_id,
                reviewer_name=name,
                status=_derive_reviewer_status(a, has_review=a.assignment_id in reviewed_assignment_ids),
                deadline=a.deadline,
                assignment_id=a.assignment_id,
                extension_days=a.extension_days,
                extension_reason=a.extension_reason,
                is_force_assigned=a.is_force_assigned or False,
                decline_reason=a.decline_reason,
                decline_comments=a.decline_comments,
            )
            for a, name in paper_assignments
        ]
        primary_author_name = None
        if p.author_ids:
            primary_author_name = author_names.get(p.author_ids[0])

        rows.append(
            LabPaperOut(
                paper_id=p.paper_id,
                title=p.title,
                status=p.status,
                display_status=display_status,
                version=p.version,
                submitted_at=p.submitted_at,
                created_at=p.created_at,
                reviewer_name=reviewer_name,
                reviewer_id=reviewer_id,
                decline_info=decline_info,
                extension_days=extension_days,
                extension_reason=extension_reason,
                assignment_id=assignment_id,
                reviewers=reviewers,
                overleaf_link=p.overleaf_link,
                author_name=primary_author_name,
                uploader_id=p.author_ids[0] if p.author_ids else None,
                author_ids=p.author_ids or [],
            )
        )
    return rows


async def _count_members(db: AsyncSession, lab_id: uuid.UUID) -> int:
    stmt = select(func.count()).select_from(LabMember).where(LabMember.lab_id == lab_id)
    return int((await db.execute(stmt)).scalar_one())


async def _count_active_invitations(db: AsyncSession, lab_id: uuid.UUID) -> int:
    """Counts invitations that are usable right now (not revoked, not
    expired, not exhausted)."""
    now = datetime.now(timezone.utc)
    stmt = select(LabInvitation).where(
        LabInvitation.lab_id == lab_id,
        LabInvitation.revoked.is_(False),
    )
    rows = (await db.execute(stmt)).scalars().all()
    count = 0
    for inv in rows:
        if inv.expires_at is not None and inv.expires_at <= now:
            continue
        if inv.max_uses is not None and inv.uses_count >= inv.max_uses:
            continue
        count += 1
    return count


# ---------------------------------------------------------------------------
# Invitations
# ---------------------------------------------------------------------------
async def list_invitations(
    db: AsyncSession, lab_id: uuid.UUID
) -> list[InvitationResponse]:
    stmt = (
        select(LabInvitation)
        .where(LabInvitation.lab_id == lab_id)
        .order_by(LabInvitation.created_at.desc())
    )
    rows = (await db.execute(stmt)).scalars().all()
    return [_to_invitation_response(inv) for inv in rows]


async def create_invitation(
    db: AsyncSession,
    *,
    lab_id: uuid.UUID,
    created_by: uuid.UUID,
    max_uses: int | None,
    expires_in_days: int | None,
) -> InvitationResponse:
    expires_at: datetime | None = None
    if expires_in_days is not None:
        expires_at = datetime.now(timezone.utc) + timedelta(days=expires_in_days)

    # Retry on the (statistically very unlikely) code collision.
    for _ in range(_MAX_CODE_RETRIES):
        inv = LabInvitation(
            lab_id=lab_id,
            code=_generate_code(),
            token=_generate_token(),
            created_by=created_by,
            expires_at=expires_at,
            max_uses=max_uses,
            uses_count=0,
            revoked=False,
        )
        db.add(inv)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            continue
        await db.refresh(inv)
        return _to_invitation_response(inv)

    raise RuntimeError("Failed to allocate a unique invitation code after retries")


async def get_invitation_by_code(
    db: AsyncSession, code: str
) -> LabInvitation | None:
    stmt = select(LabInvitation).where(LabInvitation.code == code)
    return (await db.execute(stmt)).scalar_one_or_none()


async def get_invitation_by_token(
    db: AsyncSession, token: str
) -> LabInvitation | None:
    stmt = select(LabInvitation).where(LabInvitation.token == token)
    return (await db.execute(stmt)).scalar_one_or_none()


async def is_user_member(
    db: AsyncSession, *, user_id: uuid.UUID, lab_id: uuid.UUID
) -> bool:
    stmt = select(LabMember).where(
        LabMember.user_id == user_id, LabMember.lab_id == lab_id
    )
    return (await db.execute(stmt)).scalar_one_or_none() is not None


async def is_user_director(
    db: AsyncSession, *, user_id: uuid.UUID, lab_id: uuid.UUID
) -> bool:
    stmt = select(LabDirector).where(
        LabDirector.user_id == user_id, LabDirector.lab_id == lab_id
    )
    return (await db.execute(stmt)).scalar_one_or_none() is not None


async def get_lab(db: AsyncSession, lab_id: uuid.UUID) -> Lab | None:
    return await db.get(Lab, lab_id)


async def get_director_user(db: AsyncSession, lab_id: uuid.UUID) -> User | None:
    stmt = (
        select(User)
        .join(LabDirector, LabDirector.user_id == User.user_id)
        .where(LabDirector.lab_id == lab_id)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def accept_invitation(
    db: AsyncSession, *, invitation: LabInvitation, user_id: uuid.UUID
) -> tuple[Lab, datetime]:
    """Add the user as a LabMember and bump uses_count. Caller must have
    already checked is_usable and "not already a member"."""
    member = LabMember(user_id=user_id, lab_id=invitation.lab_id)
    invitation.uses_count += 1
    db.add(member)
    await db.commit()
    await db.refresh(member)

    lab = await get_lab(db, invitation.lab_id)

    # Notify user they joined a lab
    user_result = await db.execute(select(User).where(User.user_id == user_id))
    user = user_result.scalar_one_or_none()
    if user and lab:
        send_role_assigned_email(user.email, user.full_name, lab.name)

    return lab, member.joined_at


async def remove_member(
    db: AsyncSession, *, lab_id: uuid.UUID, user_id: uuid.UUID
) -> bool:
    """Delete the LabMember row. Returns False if the user isn't in this lab.
    Caller is responsible for the self-remove / director-remove checks."""
    stmt = select(LabMember).where(
        LabMember.lab_id == lab_id, LabMember.user_id == user_id
    )
    member = (await db.execute(stmt)).scalar_one_or_none()
    if member is None:
        return False
    await db.delete(member)
    await db.commit()
    return True


async def revoke_invitation(
    db: AsyncSession, *, lab_id: uuid.UUID, invitation_id: uuid.UUID
) -> bool:
    """Soft-delete by setting revoked=True. Returns False if not found in
    this lab. Already-revoked invitations return True (idempotent)."""
    stmt = select(LabInvitation).where(
        LabInvitation.id == invitation_id,
        LabInvitation.lab_id == lab_id,
    )
    inv = (await db.execute(stmt)).scalar_one_or_none()
    if inv is None:
        return False
    if not inv.revoked:
        inv.revoked = True
        await db.commit()
    return True
