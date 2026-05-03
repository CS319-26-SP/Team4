from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.lab import Lab, LabDirector, LabMember
from app.models.lab_request import LabRequest
from app.models.paper import Paper
from app.models.user import User
from app.utils.email import generate_verification_token, send_verification_email


async def list_lab_requests(db: AsyncSession, status: str | None = "pending") -> list[LabRequest]:
    """Return all LabRequest rows, optionally filtered by status.

    Results are ordered by submission time (oldest first) so the admin
    queue surfaces the longest-pending requests at the top.

    Args:
        db: Async database session.
        status: Optional status filter ("pending", "approved", "declined").
            Pass ``None`` to return every row regardless of status.

    Returns:
        A list of LabRequest ORM instances ordered by ``created_at``
        ascending.
    """
    stmt = select(LabRequest)
    if status:
        stmt = stmt.where(LabRequest.status == status)
    stmt = stmt.order_by(LabRequest.created_at.asc())
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def get_lab_request(db: AsyncSession, request_id) -> LabRequest | None:
    """Fetch a single LabRequest by its primary key.

    Args:
        db: Async database session.
        request_id: UUID of the LabRequest to load.

    Returns:
        The matching LabRequest ORM instance, or ``None`` if no row exists.
    """
    result = await db.execute(select(LabRequest).where(LabRequest.request_id == request_id))
    return result.scalar_one_or_none()


async def approve_lab_request(db: AsyncSession, req: LabRequest) -> tuple[User, Lab]:
    """Materialize a pending LabRequest into a real User, Lab, and LabDirector.

    Generates a fresh email-verification token, creates the User using the
    request's already-hashed password, creates the Lab with the submitted
    metadata, links them via LabMember + LabDirector, marks the request
    as ``approved`` with a ``decided_at`` timestamp, and dispatches a
    verification email so the coordinator can finalize their account.
    Everything happens in a single commit so partial provisioning cannot
    leak through.

    Args:
        db: Async database session.
        req: The pending LabRequest being approved.

    Returns:
        A ``(user, lab)`` tuple of the freshly committed ORM instances.
    """
    token = generate_verification_token()
    user = User(
        email=req.email,
        password_hash=req.password_hash,
        full_name=req.full_name,
        is_email_verified=False,
        email_verification_token=token,
    )
    lab = Lab(
        name=req.lab_name,
        university=req.university,
        department=req.department,
        research_area=req.research_area,
        website=req.website,
    )
    db.add_all([user, lab])
    await db.flush()

    db.add_all(
        [
            LabMember(user_id=user.user_id, lab_id=lab.lab_id),
            LabDirector(user_id=user.user_id, lab_id=lab.lab_id),
        ]
    )

    req.status = "approved"
    req.decided_at = datetime.now(UTC)

    await db.commit()
    await db.refresh(user)
    await db.refresh(lab)

    send_verification_email(to_email=user.email, name=user.full_name, token=token)
    return user, lab


async def list_labs_with_stats(db: AsyncSession) -> list[dict]:
    """Return one row per lab with director name/email and member/paper counts.

    Used by the admin "all labs" view. Single query with outer joins so
    labs without a director or with no members still appear.
    """
    member_count = (
        select(LabMember.lab_id, func.count().label("c"))
        .group_by(LabMember.lab_id)
        .subquery()
    )
    paper_count = (
        select(Paper.lab_id, func.count().label("c"))
        .group_by(Paper.lab_id)
        .subquery()
    )

    stmt = (
        select(
            Lab.lab_id,
            Lab.name,
            Lab.created_at,
            User.full_name.label("director_name"),
            User.email.label("director_email"),
            func.coalesce(member_count.c.c, 0).label("member_count"),
            func.coalesce(paper_count.c.c, 0).label("paper_count"),
        )
        .select_from(Lab)
        .outerjoin(LabDirector, LabDirector.lab_id == Lab.lab_id)
        .outerjoin(User, User.user_id == LabDirector.user_id)
        .outerjoin(member_count, member_count.c.lab_id == Lab.lab_id)
        .outerjoin(paper_count, paper_count.c.lab_id == Lab.lab_id)
        .order_by(Lab.created_at.desc())
    )
    result = await db.execute(stmt)
    return [dict(row._mapping) for row in result.all()]


async def get_lab(db: AsyncSession, lab_id) -> Lab | None:
    """Fetch a single Lab by its primary key.

    Args:
        db: Async database session.
        lab_id: UUID of the lab to load.

    Returns:
        The matching Lab ORM instance, or ``None`` if no row exists.
    """
    result = await db.execute(select(Lab).where(Lab.lab_id == lab_id))
    return result.scalar_one_or_none()


async def delete_lab_cascade(db: AsyncSession, lab: Lab) -> None:
    """Delete a lab and everything that references it.

    Papers don't have ON DELETE CASCADE on their lab_id FK, so we delete
    them explicitly first; their children (assignments, co_authors,
    reviews, paper_reviewer_history, evaluations) cascade from papers.
    The Lab row's other dependents (lab_members, lab_directors,
    lab_invitations, venues, venue_requests, lab_badges) all have
    ON DELETE CASCADE and clean up automatically.
    """
    await db.execute(delete(Paper).where(Paper.lab_id == lab.lab_id))
    await db.delete(lab)
    await db.commit()


async def decline_lab_request(
    db: AsyncSession, req: LabRequest, reason: str | None
) -> LabRequest:
    """Mark a pending LabRequest as declined with an optional reason.

    Updates ``status`` to "declined", stores the supplied free-text
    ``reason`` (visible to admins for audit purposes), and stamps
    ``decided_at`` with the current UTC time. No User or Lab row is
    created.

    Args:
        db: Async database session.
        req: The pending LabRequest being declined.
        reason: Optional free-text explanation for the decline.

    Returns:
        The updated LabRequest ORM instance.
    """
    req.status = "declined"
    req.decline_reason = reason
    req.decided_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(req)
    return req
