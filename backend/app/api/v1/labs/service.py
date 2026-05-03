import secrets
import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import distinct, func, or_, select, update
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
from app.models.evaluation import ReviewerEvaluation
from app.models.lab import Lab, LabDirector, LabInvitation, LabMember
from app.models.paper import Paper
from app.models.review import Review
from app.models.user import User
from app.models.venue import Venue
from app.utils.email import send_role_assigned_email


# Ambiguous characters (I, O, 0, 1) intentionally excluded for user-friendly codes.
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_CODE_LENGTH = 8
_MAX_CODE_RETRIES = 10


def _generate_code() -> str:
    """Generate a short, human-typeable invitation code from an unambiguous alphabet."""
    return "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LENGTH))


def _generate_token() -> str:
    """Generate a long URL-safe token for shareable invitation links."""
    return secrets.token_urlsafe(24)


def _build_invite_url(token: str) -> str:
    """Build the public join URL the recipient clicks from an email/share."""
    base = settings.frontend_base_url.rstrip("/")
    return f"{base}/join?token={token}"


def _to_invitation_response(inv: LabInvitation) -> InvitationResponse:
    """Serialize a LabInvitation row plus its derived invite URL and usability flag."""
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
        member_type=inv.member_type,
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
        select(Lab, LabMember.joined_at, LabDirector.user_id, LabMember.member_type)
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
            member_type=member_type,
        )
        for lab, joined_at, director_uid, member_type in rows
    ]


# ---------------------------------------------------------------------------
# Lab overview / members / stats
# ---------------------------------------------------------------------------
async def get_lab_overview(db: AsyncSession, lab: Lab) -> LabResponse:
    """Return the lab summary (name, member count, current director) for the lab header."""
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
        university=lab.university,
        department=lab.department,
        research_area=lab.research_area,
        website=lab.website,
    )


async def update_lab_info(
    db: AsyncSession,
    lab: Lab,
    name: str | None,
    university: str | None,
    department: str | None,
    research_area: str | None,
    website: str | None,
) -> LabResponse:
    if name is not None:
        lab.name = name
    lab.university = university
    lab.department = department
    lab.research_area = research_area
    lab.website = website
    await db.commit()
    await db.refresh(lab)
    return await get_lab_overview(db, lab)


async def compute_user_workloads(
    db: AsyncSession, user_ids: set[uuid.UUID], lab_id: uuid.UUID
) -> dict[uuid.UUID, int]:
    """Count papers each user is actively reviewing in a given lab.

    Active = accepted assignment with no review submitted yet.
    Papers where the user is only an author are not counted.
    """
    if not user_ids:
        return {}

    rows = (
        await db.execute(
            select(Assignment.reviewer_id, func.count(Assignment.assignment_id).label("cnt"))
            .outerjoin(Review, Review.assignment_id == Assignment.assignment_id)
            .join(Paper, Paper.paper_id == Assignment.paper_id)
            .where(
                Assignment.reviewer_id.in_(user_ids),
                Paper.lab_id == lab_id,
                Assignment.accepted == True,  # noqa: E712
                Review.submitted_at.is_(None),
            )
            .group_by(Assignment.reviewer_id)
        )
    ).all()

    return {row.reviewer_id: row.cnt for row in rows}


async def list_lab_members(db: AsyncSession, lab_id: uuid.UUID) -> list[LabMemberResponse]:
    """List members of a lab with director flag and live workload score.

    Workload is computed globally (not lab-scoped) and persisted back onto the
    LabMember row so other queries see fresh values.
    """
    # Collect member user_ids first so we can compute global workloads
    member_id_rows = (
        await db.execute(select(LabMember.user_id).where(LabMember.lab_id == lab_id))
    ).scalars().all()
    member_ids = set(member_id_rows)
    workloads = await compute_user_workloads(db, member_ids, lab_id)

    # Count published papers per author in this lab
    pub_rows = (
        await db.execute(
            select(Paper.author_ids).where(
                Paper.lab_id == lab_id, Paper.status == "published"
            )
        )
    ).scalars().all()
    published_counts: dict[uuid.UUID, int] = defaultdict(int)
    for author_ids in pub_rows:
        for aid in (author_ids or []):
            if aid in member_ids:
                published_counts[aid] += 1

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
                member_type=lab_member.member_type,
                published_papers_count=published_counts.get(user.user_id, 0),
            )
        )

    await db.commit()
    return result


async def update_member_type(
    db: AsyncSession, lab_id: uuid.UUID, user_id: uuid.UUID, member_type: str
) -> bool:
    row = (
        await db.execute(
            select(LabMember).where(
                LabMember.lab_id == lab_id, LabMember.user_id == user_id
            )
        )
    ).scalar_one_or_none()
    if row is None:
        return False
    row.member_type = member_type
    await db.commit()
    return True


async def get_lab_settings(db: AsyncSession, lab_id: uuid.UUID) -> dict:
    lab = (await db.execute(select(Lab).where(Lab.lab_id == lab_id))).scalar_one_or_none()
    return {"max_review_count": lab.max_review_count if lab else 7}


async def update_lab_settings(
    db: AsyncSession, lab_id: uuid.UUID, max_review_count: int
) -> dict:
    lab = (await db.execute(select(Lab).where(Lab.lab_id == lab_id))).scalar_one_or_none()
    if lab:
        lab.max_review_count = max_review_count
        await db.commit()
    return {"max_review_count": lab.max_review_count if lab else max_review_count}


def _normalize_ai_settings(lab: Lab | None) -> dict:
    provider = (lab.ai_provider if lab and lab.ai_provider else "gemini").lower()
    model_name = lab.ai_model_name if lab and lab.ai_model_name else "gemini-2.5-pro"
    endpoint_url = lab.ai_endpoint_url if lab else None
    effort = (lab.ai_effort if lab and lab.ai_effort else "medium").lower()
    instructions = lab.ai_system_instructions if lab else None
    has_api_key = bool(lab.ai_api_key) if lab else False
    return {
        "provider": provider,
        "model_name": model_name,
        "endpoint_url": endpoint_url,
        "effort": effort,
        "has_api_key": has_api_key,
        "additional_system_instructions": instructions,
    }


async def get_lab_ai_settings(db: AsyncSession, lab_id: uuid.UUID) -> dict:
    lab = (await db.execute(select(Lab).where(Lab.lab_id == lab_id))).scalar_one_or_none()
    return _normalize_ai_settings(lab)


async def update_lab_ai_settings(
    db: AsyncSession,
    lab_id: uuid.UUID,
    provider: str,
    model_name: str,
    endpoint_url: str | None,
    effort: str,
    api_key: str | None,
    additional_system_instructions: str | None,
) -> dict:
    lab = (await db.execute(select(Lab).where(Lab.lab_id == lab_id))).scalar_one_or_none()
    if lab:
        lab.ai_provider = provider.lower()
        lab.ai_model_name = model_name
        lab.ai_endpoint_url = endpoint_url
        lab.ai_effort = effort.lower()
        lab.ai_system_instructions = additional_system_instructions
        cleaned_api_key = (api_key or "").strip()
        if cleaned_api_key:
            lab.ai_api_key = cleaned_api_key
        await db.commit()
    return _normalize_ai_settings(lab)


async def build_agent_ai_settings(db: AsyncSession, lab_id: uuid.UUID) -> dict | None:
    lab = (await db.execute(select(Lab).where(Lab.lab_id == lab_id))).scalar_one_or_none()
    if not lab:
        return None
    return {
        "provider": (lab.ai_provider or "gemini").lower(),
        "api_key": lab.ai_api_key,
        "endpoint_url": lab.ai_endpoint_url,
        "model_name": lab.ai_model_name or "gemini-2.5-pro",
        "effort": (lab.ai_effort or "medium").lower(),
        "additional_system_instructions": lab.ai_system_instructions,
    }


async def get_lab_ai_settings_for_agent_test(db: AsyncSession, lab_id: uuid.UUID) -> dict:
    lab = (await db.execute(select(Lab).where(Lab.lab_id == lab_id))).scalar_one_or_none()
    if not lab:
        return {
            "provider": "gemini",
            "api_key": None,
            "endpoint_url": None,
            "model_name": "gemini-2.5-pro",
            "effort": "medium",
            "additional_system_instructions": None,
        }
    return {
        "provider": (lab.ai_provider or "gemini").lower(),
        "api_key": lab.ai_api_key,
        "endpoint_url": lab.ai_endpoint_url,
        "model_name": lab.ai_model_name or "gemini-2.5-pro",
        "effort": (lab.ai_effort or "medium").lower(),
        "additional_system_instructions": lab.ai_system_instructions,
    }


async def get_lab_stats(db: AsyncSession, lab_id: uuid.UUID) -> dict:
    """Aggregate counts shown on the director dashboard cards (members, in-review, total, invites)."""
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
    """Map an Assignment row to a single status label for the reviewer chip in the UI."""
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
    if paper.status in ("accepted", "rejected", "published"):
        return paper.status, None, None, None, None, None, None

    if not assignments_with_names:
        return "awaiting_assignment", None, None, None, None, None, None

    active = [(a, n) for a, n in assignments_with_names if a.accepted is True]
    pending = [(a, n) for a, n in assignments_with_names if a.accepted is None]
    if active:
        # Don't mark review_done while another reviewer is still pending —
        # the paper is "complete" only after every non-declined reviewer
        # has actually submitted their review.
        if (
            not pending
            and reviewed_assignment_ids is not None
            and all(a.assignment_id in reviewed_assignment_ids for a, _ in active)
        ):
            a, name = active[0]
            return "review_done", None, None, None, name, a.reviewer_id, a.assignment_id

        # Check all active reviewers for any pending extension
        for a, name in active:
            if a.extension_requested and a.extension_approved is None:
                return "extension_requested", None, a.extension_days, a.extension_reason, name, a.reviewer_id, a.assignment_id

        # If some reviewers haven't accepted yet, surface that — it tells the
        # coordinator that the paper isn't fully under review.
        if pending:
            for a, name in pending:
                if a.extension_requested and a.extension_approved is None:
                    return "extension_requested", None, a.extension_days, a.extension_reason, name, a.reviewer_id, a.assignment_id
            a, name = pending[0]
            return "pending_acceptance", None, None, None, name, a.reviewer_id, a.assignment_id

        a, name = active[0]
        return "in_review", None, None, None, name, a.reviewer_id, a.assignment_id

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
    """Return all papers in the lab with reviewer roster, derived display status, and primary author.

    Batches author and assignment lookups so the director's papers table renders in one round-trip.
    """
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

    # Fetch all assignments for these papers with reviewer display names.
    # Old-round assignments are kept here so the UI can show full version
    # history; current-round-only filtering is applied later for the
    # display_status computation.
    assignments_q = await db.execute(
        select(Assignment, User.full_name, User.email)
        .outerjoin(User, User.user_id == Assignment.reviewer_id)
        .where(Assignment.paper_id.in_(paper_ids))
        .order_by(Assignment.created_at.desc())
    )
    paper_submitted_at: dict[uuid.UUID, "datetime | None"] = {p.paper_id: p.submitted_at for p in papers}

    all_assignments_by_paper: dict[uuid.UUID, list] = defaultdict(list)
    current_round_by_paper: dict[uuid.UUID, list] = defaultdict(list)
    for a, full_name, email in assignments_q.all():
        display_name = full_name or email
        all_assignments_by_paper[a.paper_id].append((a, display_name))
        cutoff = paper_submitted_at.get(a.paper_id)
        if cutoff is not None and a.created_at is not None and a.created_at < cutoff:
            continue
        current_round_by_paper[a.paper_id].append((a, display_name))

    # Fetch reviews keyed by assignment_id so we can attach the submit time.
    all_assignment_ids = [a.assignment_id for asmts in all_assignments_by_paper.values() for a, _ in asmts]
    reviews_by_assignment: dict[uuid.UUID, Review] = {}
    if all_assignment_ids:
        reviews_q = await db.execute(
            select(Review).where(Review.assignment_id.in_(all_assignment_ids))
        )
        for r in reviews_q.scalars().all():
            reviews_by_assignment[r.assignment_id] = r
    reviewed_assignment_ids: set[uuid.UUID] = set(reviews_by_assignment.keys())

    # Fetch ReviewerEvaluation rows so we can show the author's rating of
    # each reviewer. Across resubmits the same (paper, reviewer) pair can
    # have multiple evaluations (one per round). To attach each eval to the
    # right round, we first compute each round's start time from the
    # assignment.paper_version stamp, then bucket evaluations by which
    # round-window their submitted_at falls into.
    eval_score_by_assignment: dict[uuid.UUID, float] = {}
    if paper_ids:
        evals_q = await db.execute(
            select(ReviewerEvaluation).where(ReviewerEvaluation.paper_id.in_(paper_ids))
        )
        evals_by_paper: dict[uuid.UUID, list] = defaultdict(list)
        for ev in evals_q.scalars().all():
            evals_by_paper[ev.paper_id].append(ev)

        epoch = datetime.min.replace(tzinfo=timezone.utc)

        for paper_id, asmts in all_assignments_by_paper.items():
            paper_evals = evals_by_paper.get(paper_id, [])
            if not paper_evals:
                continue

            # Round window = [first assignment.created_at of that version, next version's start).
            # Pre-migration rows with paper_version=NULL collapse into "earlier" with start=epoch.
            version_starts: dict[str, datetime] = {}
            for a, _ in asmts:
                v = a.paper_version or "earlier"
                start = a.created_at or epoch
                if v == "earlier":
                    start = epoch
                if v not in version_starts or start < version_starts[v]:
                    version_starts[v] = start
            ordered = sorted(version_starts.items(), key=lambda kv: kv[1])

            def _version_for(ts):
                if ts is None:
                    return ordered[0][0] if ordered else None
                chosen = ordered[0][0]
                for v, start in ordered:
                    if start <= ts:
                        chosen = v
                    else:
                        break
                return chosen

            # For each evaluation, find its round, then attach to that
            # reviewer's assignment in that round.
            asmts_by_pair_version: dict[tuple[uuid.UUID, str], list] = defaultdict(list)
            for a, _ in asmts:
                key = (a.reviewer_id, a.paper_version or "earlier")
                asmts_by_pair_version[key].append(a)

            for ev in paper_evals:
                version = _version_for(ev.submitted_at)
                if version is None:
                    continue
                candidates = asmts_by_pair_version.get((ev.reviewer_id, version), [])
                if not candidates:
                    continue
                # Prefer an assignment that doesn't already have an eval (in
                # the rare case of multiple assignments to the same reviewer
                # in one round, e.g. force-reassign).
                target = next(
                    (a for a in candidates if a.assignment_id not in eval_score_by_assignment),
                    candidates[0],
                )
                eval_score_by_assignment[target.assignment_id] = ev.average_score

    # Resolve venue names so the UI can display the rejecting/target venue.
    venue_ids = {p.venue_id for p in papers if p.venue_id is not None}
    venue_name_map: dict[uuid.UUID, str] = {}
    if venue_ids:
        venues_q = await db.execute(
            select(Venue.venue_id, Venue.name).where(Venue.venue_id.in_(list(venue_ids)))
        )
        venue_name_map = {vid: name for vid, name in venues_q.all()}

    rows: list[LabPaperOut] = []
    for p in papers:
        current_round = current_round_by_paper.get(p.paper_id, [])
        all_assignments = all_assignments_by_paper.get(p.paper_id, [])
        display_status, decline_info, extension_days, extension_reason, reviewer_name, reviewer_id, assignment_id = (
            _compute_paper_display_status(p, current_round, reviewed_assignment_ids)
        )
        reviewers = []
        for a, name in all_assignments:
            review = reviews_by_assignment.get(a.assignment_id)
            # Stamp old (pre-migration) rows with a best-effort version label:
            # if the assignment predates the latest submitted_at we know it
            # belongs to an earlier round, otherwise it's the current version.
            version_label = a.paper_version
            if version_label is None:
                cutoff = paper_submitted_at.get(p.paper_id)
                if cutoff is not None and a.created_at is not None and a.created_at < cutoff:
                    version_label = "earlier"
                else:
                    version_label = p.version
            reviewers.append(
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
                    paper_version=version_label,
                    review_submitted_at=review.submitted_at if review else None,
                    assigned_at=a.created_at,
                    evaluation_score=eval_score_by_assignment.get(a.assignment_id),
                )
            )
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
                venue_id=p.venue_id,
                venue_name=venue_name_map.get(p.venue_id) if p.venue_id else None,
                feedback_file_name=p.feedback_file_name,
            )
        )
    return rows


async def get_lab_charts(db: AsyncSession, lab_id: uuid.UUID) -> dict:
    # Paper status distribution — all papers in the lab
    status_rows = (
        await db.execute(
            select(Paper.status, func.count().label("cnt"))
            .where(Paper.lab_id == lab_id)
            .group_by(Paper.status)
        )
    ).all()
    paper_status = [{"status": row.status, "count": row.cnt} for row in status_rows]

    # Reviewer points ranking — all members of the lab
    reviews_in_lab = (
        select(func.count(Review.review_id))
        .select_from(Review)
        .join(Assignment, Assignment.assignment_id == Review.assignment_id)
        .join(Paper, Paper.paper_id == Assignment.paper_id)
        .where(
            Assignment.reviewer_id == LabMember.user_id,
            Paper.lab_id == lab_id,
        )
        .correlate(LabMember)
        .scalar_subquery()
    )
    points_rows = (
        await db.execute(
            select(
                User.user_id,
                func.coalesce(User.full_name, User.email).label("name"),
                LabMember.reviewer_point,
                reviews_in_lab.label("reviews_completed"),
            )
            .select_from(LabMember)
            .join(User, User.user_id == LabMember.user_id)
            .where(LabMember.lab_id == lab_id)
            .order_by(LabMember.reviewer_point.desc())
            .limit(15)
        )
    ).all()
    reviewer_points = [
        {
            "user_id": str(row.user_id),
            "name": row.name or "Unknown",
            "reviewer_point": float(row.reviewer_point or 0),
            "reviews_completed": int(row.reviews_completed or 0),
        }
        for row in points_rows
    ]
    return {"paper_status": paper_status, "reviewer_points": reviewer_points}


async def get_member_charts(
    db: AsyncSession, lab_id: uuid.UUID, user_id: uuid.UUID
) -> dict:
    eval_rows = (
        await db.execute(
            select(ReviewerEvaluation.submitted_at, ReviewerEvaluation.average_score)
            .where(
                ReviewerEvaluation.reviewer_id == user_id,
                ReviewerEvaluation.submitted_at.isnot(None),
            )
            .order_by(ReviewerEvaluation.submitted_at)
        )
    ).all()
    m_scores: dict[str, list[float]] = defaultdict(list)
    for ts, score in eval_rows:
        m_scores[str(ts)[:7]].append(float(score))
    evaluation_trend = [
        {"month": m, "avg_score": round(sum(v) / len(v), 2)}
        for m, v in sorted(m_scores.items())
    ]

    activity_rows = (
        await db.execute(
            select(Review.submitted_at)
            .join(Assignment, Assignment.assignment_id == Review.assignment_id)
            .join(Paper, Paper.paper_id == Assignment.paper_id)
            .where(
                Assignment.reviewer_id == user_id,
                Paper.lab_id == lab_id,
                Review.submitted_at.isnot(None),
            )
            .order_by(Review.submitted_at)
        )
    ).all()
    m_counts: dict[str, int] = defaultdict(int)
    for (ts,) in activity_rows:
        m_counts[str(ts)[:7]] += 1
    review_activity = [
        {"month": m, "count": c}
        for m, c in sorted(m_counts.items())
    ]

    return {"evaluation_trend": evaluation_trend, "review_activity": review_activity}


async def _count_members(db: AsyncSession, lab_id: uuid.UUID) -> int:
    """Return the number of LabMember rows for this lab."""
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
    """List every invitation ever issued for this lab (including revoked/expired) for the admin view."""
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
    member_type: str = "member",
) -> InvitationResponse:
    """Create a new invitation, retrying on the rare code collision against the unique index."""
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
            member_type=member_type,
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
    """Look up an invitation by its short user-typed code."""
    stmt = select(LabInvitation).where(LabInvitation.code == code)
    return (await db.execute(stmt)).scalar_one_or_none()


async def get_invitation_by_token(
    db: AsyncSession, token: str
) -> LabInvitation | None:
    """Look up an invitation by its long URL token (from a shared link)."""
    stmt = select(LabInvitation).where(LabInvitation.token == token)
    return (await db.execute(stmt)).scalar_one_or_none()


async def is_user_member(
    db: AsyncSession, *, user_id: uuid.UUID, lab_id: uuid.UUID
) -> bool:
    """True if the user has a LabMember row for this lab."""
    stmt = select(LabMember).where(
        LabMember.user_id == user_id, LabMember.lab_id == lab_id
    )
    return (await db.execute(stmt)).scalar_one_or_none() is not None


async def is_user_director(
    db: AsyncSession, *, user_id: uuid.UUID, lab_id: uuid.UUID
) -> bool:
    """True if the user has a LabDirector row for this lab."""
    stmt = select(LabDirector).where(
        LabDirector.user_id == user_id, LabDirector.lab_id == lab_id
    )
    return (await db.execute(stmt)).scalar_one_or_none() is not None


async def get_lab(db: AsyncSession, lab_id: uuid.UUID) -> Lab | None:
    """Fetch a Lab by primary key, or None."""
    return await db.get(Lab, lab_id)


async def get_director_user(db: AsyncSession, lab_id: uuid.UUID) -> User | None:
    """Return the User who currently holds the director seat of this lab."""
    stmt = (
        select(User)
        .join(LabDirector, LabDirector.user_id == User.user_id)
        .where(LabDirector.lab_id == lab_id)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def accept_invitation(
    db: AsyncSession, *, invitation: LabInvitation, user_id: uuid.UUID
) -> tuple[Lab, datetime] | None:
    """Atomically claim a slot on the invitation and add the user as a
    LabMember. Returns ``None`` if the invitation became unusable between
    the caller's is_usable check and now (race with another joiner, or a
    revoke / expiry that just landed). Caller must have already checked
    ``not already a member``."""
    now = datetime.now(timezone.utc)

    # Atomic claim. Every is_usable condition is re-asserted in the WHERE
    # clause so two parallel joiners on a max_uses=1 invitation cannot both
    # succeed — only one UPDATE flips uses_count, the other matches 0 rows.
    result = await db.execute(
        update(LabInvitation)
        .where(
            LabInvitation.id == invitation.id,
            LabInvitation.revoked.is_(False),
            or_(
                LabInvitation.expires_at.is_(None),
                LabInvitation.expires_at > now,
            ),
            or_(
                LabInvitation.max_uses.is_(None),
                LabInvitation.uses_count < LabInvitation.max_uses,
            ),
        )
        .values(uses_count=LabInvitation.uses_count + 1)
    )
    if result.rowcount == 0:
        # Lost the race or invitation was just revoked / expired.
        return None

    member = LabMember(
        user_id=user_id, lab_id=invitation.lab_id, member_type=invitation.member_type
    )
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
    """Hard-delete the invitation row. Returns False if not found in this lab."""
    stmt = select(LabInvitation).where(
        LabInvitation.id == invitation_id,
        LabInvitation.lab_id == lab_id,
    )
    inv = (await db.execute(stmt)).scalar_one_or_none()
    if inv is None:
        return False
    await db.delete(inv)
    await db.commit()
    return True
