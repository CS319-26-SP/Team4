from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import exists, func as sqlfunc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from typing import Optional
from uuid import UUID
from datetime import datetime, timedelta, timezone, date

from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.models.lab import Lab, LabDirector, LabMember
from app.models.user import User
from app.models.assignment import Assignment
from app.models.paper import Paper
from app.models.review import Review
from app.api.v1.labs.dependencies import get_active_lab
from app.utils.email import send_reviewer_assigned_email, send_deadline_extended_email

router = APIRouter()


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class AssignmentOut(BaseModel):
    assignment_id: UUID
    paper_id: UUID
    reviewer_id: UUID
    title: Optional[str] = None
    status: str = "pending"
    deadline: Optional[datetime] = None
    accepted: Optional[bool] = None
    version: str = "v1.0"
    created_at: Optional[datetime] = None
    assigned_by: Optional[UUID] = None
    reviewer_email: Optional[str] = None
    reviewer_name: Optional[str] = None
    extension_requested: bool = False
    extension_approved: Optional[bool] = None
    extension_days: Optional[int] = None
    extension_reason: Optional[str] = None
    is_force_assigned: bool = False


class DeclinePayload(BaseModel):
    reason: str
    comments: Optional[str] = None


class ExtensionPayload(BaseModel):
    reason: str
    days: int


class AssignmentCreate(BaseModel):
    paper_id: UUID
    reviewer_id: UUID
    deadline: Optional[datetime] = None


# ---------------------------------------------------------------------------
# Helper: derive status string from Assignment fields
# ---------------------------------------------------------------------------

def _derive_status(assignment: Assignment) -> str:
    """Derive a human-readable status from the Assignment model fields.

    The Assignment model has no 'status' column — state is derived:
      - accepted IS NULL + extension pending → extension_requested
      - accepted IS NULL  → pending
      - accepted = TRUE   → in_progress
      - accepted = FALSE  → declined
      - extension_requested = TRUE → extension_requested
    """
    if assignment.accepted is None:
        if assignment.extension_requested and assignment.extension_approved is None:
            return "extension_requested"
        return "pending"
    if assignment.accepted is False:
        return "declined"
    # accepted is True
    if assignment.extension_requested and assignment.extension_approved is None:
        return "extension_requested"
    return "in_progress"


# ---------------------------------------------------------------------------
# Reviewer endpoints — reviewer assignment
# ---------------------------------------------------------------------------

# reviewer assignment: list my assignments
@router.get("", response_model=list[AssignmentOut])
async def list_assignments(
    current_user: User = Depends(get_current_user),
    active_lab: Lab = Depends(get_active_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """List assignments for the current reviewer, scoped to the active lab."""
    stmt = (
        select(Assignment, Paper.title, Paper.version, User.email, User.full_name)
        .join(Paper, Paper.paper_id == Assignment.paper_id)
        .outerjoin(User, User.user_id == Assignment.reviewer_id)
        .where(Assignment.reviewer_id == current_user.user_id, Paper.lab_id == active_lab.lab_id)
        .order_by(Assignment.created_at.desc())
    )
    result = await db.execute(stmt)
    rows = result.all()

    return [
        AssignmentOut(
            assignment_id=a.assignment_id,
            paper_id=a.paper_id,
            reviewer_id=a.reviewer_id,
            title=title,
            status=_derive_status(a),
            deadline=a.deadline,
            accepted=a.accepted,
            version=version or "v1.0",
            created_at=a.created_at,
            assigned_by=a.assigned_by,
            reviewer_email=email,
            reviewer_name=name,
            extension_requested=a.extension_requested or False,
            extension_approved=a.extension_approved,
            extension_days=a.extension_days,
            extension_reason=a.extension_reason,
            is_force_assigned=a.is_force_assigned or False,
        )
        for a, title, version, email, name in rows
    ]


# reviewer assignment: lab coordinator creates assignment
@router.post("", response_model=AssignmentOut, status_code=201)
async def create_assignment(
    payload: AssignmentCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Assign a reviewer to a paper (Lab Coordinator only).

    The caller must be a lab director for the lab that owns the paper.
    The reviewer must be a member of the same lab.
    """
    # 1. Verify the paper exists and get its lab_id
    paper_result = await db.execute(
        select(Paper).where(Paper.paper_id == payload.paper_id)
    )
    paper = paper_result.scalar_one_or_none()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    # 2. Verify the caller is a lab director for this paper's lab
    director_result = await db.execute(
        select(LabDirector).where(
            LabDirector.user_id == current_user.user_id,
            LabDirector.lab_id == paper.lab_id,
        )
    )
    if director_result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=403,
            detail="Only the lab director can assign reviewers",
        )

    # 3. Verify the reviewer exists
    reviewer_result = await db.execute(
        select(User).where(User.user_id == payload.reviewer_id)
    )
    reviewer = reviewer_result.scalar_one_or_none()
    if not reviewer:
        raise HTTPException(status_code=404, detail="Reviewer user not found")

    # 4. Verify the reviewer is a non-guest member of the same lab
    member_result = await db.execute(
        select(LabMember).where(
            LabMember.user_id == payload.reviewer_id,
            LabMember.lab_id == paper.lab_id,
        )
    )
    reviewer_member = member_result.scalar_one_or_none()
    if reviewer_member is None:
        raise HTTPException(
            status_code=400,
            detail="Reviewer must be a member of the paper's lab",
        )
    if reviewer_member.member_type == "guest":
        raise HTTPException(
            status_code=400,
            detail="Guest members cannot be assigned as reviewers",
        )

    # 5. Prevent authors from reviewing their own paper
    if payload.reviewer_id in (paper.author_ids or []):
        raise HTTPException(
            status_code=400,
            detail="An author of the paper cannot be assigned as its reviewer",
        )

    # 6. Prevent duplicate assignment in the *current* submission round.
    # After a resubmit, paper.submitted_at is bumped — older assignments belong
    # to a previous round and must not block a fresh re-assignment.
    dup_filters = [
        Assignment.paper_id == payload.paper_id,
        Assignment.reviewer_id == payload.reviewer_id,
    ]
    if paper.submitted_at is not None:
        dup_filters.append(Assignment.created_at >= paper.submitted_at)
    dup_result = await db.execute(select(Assignment).where(*dup_filters))
    if dup_result.scalars().first() is not None:
        raise HTTPException(
            status_code=409,
            detail="This reviewer is already assigned to this paper",
        )

    # 6.5. Enforce per-lab reviewer load cap (lab.max_review_count).
    # "Open" = not declined (accepted IS NULL or TRUE) and no review submitted
    # yet. The Lab.max_review_count column was added in migration 0022 but
    # was never enforced — without this, a coordinator can pile arbitrary
    # papers on one reviewer.
    lab_cap = (
        await db.execute(select(Lab.max_review_count).where(Lab.lab_id == paper.lab_id))
    ).scalar_one_or_none() or 7

    open_count = (
        await db.execute(
            select(sqlfunc.count(Assignment.assignment_id))
            .select_from(Assignment)
            .join(Paper, Paper.paper_id == Assignment.paper_id)
            .where(
                Assignment.reviewer_id == payload.reviewer_id,
                Paper.lab_id == paper.lab_id,
                Assignment.accepted.is_not(False),
                ~exists().where(Review.assignment_id == Assignment.assignment_id),
            )
        )
    ).scalar_one()

    if open_count >= lab_cap:
        raise HTTPException(
            status_code=409,
            detail=(
                f"This reviewer already has {open_count} open assignment(s); "
                f"the lab limit is {lab_cap}."
            ),
        )

    # 7. Default deadline to 14 days from now if not provided
    deadline = payload.deadline or (datetime.now(timezone.utc) + timedelta(days=14))

    # 8. Create the assignment. The partial unique index on
    # (paper_id, reviewer_id, paper_version) — added in migration 0025 —
    # closes the SELECT-then-INSERT race where two coordinators could
    # create duplicate assignments in parallel. Translate the resulting
    # IntegrityError into the same 409 the dup-check would have raised.
    assignment = Assignment(
        paper_id=payload.paper_id,
        reviewer_id=payload.reviewer_id,
        assigned_by=current_user.user_id,
        deadline=deadline,
        paper_version=paper.version or "v1.0",
    )
    db.add(assignment)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This reviewer is already assigned to this paper",
        )
    await db.refresh(assignment)

    deadline_str = assignment.deadline.strftime("%B %d, %Y") if assignment.deadline else "TBD"
    send_reviewer_assigned_email(reviewer.email, reviewer.full_name, paper.title, deadline_str)

    return AssignmentOut(
        assignment_id=assignment.assignment_id,
        paper_id=assignment.paper_id,
        reviewer_id=assignment.reviewer_id,
        title=paper.title,
        status="pending",
        deadline=assignment.deadline,
        accepted=assignment.accepted,
        version=paper.version or "v1.0",
        created_at=assignment.created_at,
        assigned_by=assignment.assigned_by,
        reviewer_email=reviewer.email,
        reviewer_name=reviewer.full_name,
    )


# reviewer assignment: lab coordinator lists all assignments for their lab
@router.get("/lab", response_model=list[AssignmentOut])
async def list_lab_assignments(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """List all assignments for papers in the director's lab.

    Only accessible by lab directors. Returns every assignment for
    every paper belonging to the caller's lab.
    """
    # Get the lab(s) the user directs
    director_result = await db.execute(
        select(LabDirector.lab_id).where(LabDirector.user_id == current_user.user_id)
    )
    lab_ids = [row[0] for row in director_result.all()]
    if not lab_ids:
        raise HTTPException(
            status_code=403,
            detail="Only lab directors can view lab assignments",
        )

    stmt = (
        select(Assignment, Paper.title, Paper.version, User.email, User.full_name)
        .join(Paper, Paper.paper_id == Assignment.paper_id)
        .outerjoin(User, User.user_id == Assignment.reviewer_id)
        .where(Paper.lab_id.in_(lab_ids))
        .order_by(Assignment.created_at.desc())
    )
    result = await db.execute(stmt)
    rows = result.all()

    return [
        AssignmentOut(
            assignment_id=a.assignment_id,
            paper_id=a.paper_id,
            reviewer_id=a.reviewer_id,
            title=title,
            status=_derive_status(a),
            deadline=a.deadline,
            accepted=a.accepted,
            version=version or "v1.0",
            created_at=a.created_at,
            assigned_by=a.assigned_by,
            reviewer_email=email,
            reviewer_name=name,
            extension_requested=a.extension_requested or False,
            extension_approved=a.extension_approved,
            extension_days=a.extension_days,
            extension_reason=a.extension_reason,
            is_force_assigned=a.is_force_assigned or False,
        )
        for a, title, version, email, name in rows
    ]


# reviewer assignment: accept
@router.patch("/{assignment_id}/accept")
async def accept_assignment(
    assignment_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Accept a review assignment."""
    result = await db.execute(
        select(Assignment).where(
            Assignment.assignment_id == assignment_id,
            Assignment.reviewer_id == current_user.user_id,
        )
    )
    assignment = result.scalar_one_or_none()
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")

    assignment.accepted = True
    await db.commit()
    return {"detail": "Assignment accepted"}


# reviewer assignment: decline
@router.patch("/{assignment_id}/decline")
async def decline_assignment(
    assignment_id: UUID,
    payload: DeclinePayload,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Decline a review assignment with a reason."""
    result = await db.execute(
        select(Assignment).where(
            Assignment.assignment_id == assignment_id,
            Assignment.reviewer_id == current_user.user_id,
        )
    )
    assignment = result.scalar_one_or_none()
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")

    if assignment.is_force_assigned:
        raise HTTPException(
            status_code=403,
            detail="This assignment was force-assigned and cannot be declined. You may request an extension or accept it.",
        )

    assignment.accepted = False
    assignment.decline_reason = payload.reason
    assignment.decline_comments = payload.comments
    await db.commit()
    return {"detail": "Assignment declined"}


# reviewer assignment: request extension
@router.post("/{assignment_id}/extension")
async def request_extension(
    assignment_id: UUID,
    payload: ExtensionPayload,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Request a deadline extension for an assignment."""
    result = await db.execute(
        select(Assignment).where(
            Assignment.assignment_id == assignment_id,
            Assignment.reviewer_id == current_user.user_id,
        )
    )
    assignment = result.scalar_one_or_none()
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")

    if assignment.accepted is not None:
        raise HTTPException(
            status_code=400,
            detail="Extensions can only be requested before accepting an assignment. Once accepted, the deadline is final.",
        )

    if not assignment.extension_requested and assignment.extension_approved is False:
        raise HTTPException(
            status_code=400,
            detail="Your extension request was already rejected for this assignment. No further extensions can be requested.",
        )

    assignment.extension_requested = True
    assignment.extension_approved = None
    assignment.extension_reason = payload.reason
    assignment.extension_days = payload.days
    await db.commit()
    return {"detail": "Extension requested", "days": payload.days}


class ExtensionAcceptPayload(BaseModel):
    new_deadline: date
    note: Optional[str] = None


# lab coordinator: force-reassign a declined assignment back to pending
@router.patch("/{assignment_id}/force")
async def force_assign(
    assignment_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Reset a declined assignment back to pending (Lab Coordinator only).

    Allows the coordinator to force-reassign a paper to the reviewer who
    previously declined it, bypassing the normal accept/decline flow.
    """
    result = await db.execute(
        select(Assignment, Paper.lab_id)
        .join(Paper, Paper.paper_id == Assignment.paper_id)
        .where(Assignment.assignment_id == assignment_id)
    )
    row = result.one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Assignment not found")
    assignment, lab_id = row

    dir_result = await db.execute(
        select(LabDirector).where(
            LabDirector.user_id == current_user.user_id,
            LabDirector.lab_id == lab_id,
        )
    )
    if dir_result.scalar_one_or_none() is None:
        raise HTTPException(status_code=403, detail="Only the lab director can force-assign")

    if assignment.accepted is not False:
        raise HTTPException(status_code=400, detail="Assignment has not been declined")

    assignment.accepted = None
    assignment.decline_reason = None
    assignment.decline_comments = None
    assignment.is_force_assigned = True
    # Clear any stale extension state so the reviewer starts fresh
    assignment.extension_requested = False
    assignment.extension_approved = None
    assignment.extension_reason = None
    assignment.extension_days = None
    assignment.extension_decided_at = None
    await db.commit()
    return {"detail": "Assignment force-reassigned to pending"}


# lab coordinator: accept extension request
@router.patch("/{assignment_id}/extension/accept")
async def accept_extension(
    assignment_id: UUID,
    payload: ExtensionAcceptPayload,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Accept a reviewer's extension request and extend the deadline."""
    result = await db.execute(
        select(Assignment, Paper.lab_id)
        .join(Paper, Paper.paper_id == Assignment.paper_id)
        .where(Assignment.assignment_id == assignment_id)
    )
    row = result.one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Assignment not found")
    assignment, lab_id = row

    dir_result = await db.execute(
        select(LabDirector).where(
            LabDirector.user_id == current_user.user_id,
            LabDirector.lab_id == lab_id,
        )
    )
    if dir_result.scalar_one_or_none() is None:
        raise HTTPException(status_code=403, detail="Only the lab director can accept extensions")

    new_dt = datetime(
        payload.new_deadline.year,
        payload.new_deadline.month,
        payload.new_deadline.day,
        12, 0, 0,
        tzinfo=timezone.utc,
    )
    assignment.deadline = new_dt
    assignment.extension_approved = True
    assignment.extension_requested = False
    assignment.extension_decided_at = datetime.now(timezone.utc)
    await db.commit()

    # Notify reviewer
    reviewer_result = await db.execute(select(User).where(User.user_id == assignment.reviewer_id))
    reviewer = reviewer_result.scalar_one_or_none()
    paper_result = await db.execute(select(Paper).where(Paper.paper_id == assignment.paper_id))
    paper = paper_result.scalar_one_or_none()
    if reviewer and paper:
        send_deadline_extended_email(
            reviewer.email, reviewer.full_name,
            paper.title, new_dt.strftime("%B %d, %Y"),
        )

    return {"detail": "Extension accepted", "new_deadline": assignment.deadline.isoformat()}


# lab coordinator: reject extension request
@router.patch("/{assignment_id}/extension/reject")
async def reject_extension(
    assignment_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Reject a reviewer's extension request."""
    result = await db.execute(
        select(Assignment, Paper.lab_id)
        .join(Paper, Paper.paper_id == Assignment.paper_id)
        .where(Assignment.assignment_id == assignment_id)
    )
    row = result.one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Assignment not found")
    assignment, lab_id = row

    dir_result = await db.execute(
        select(LabDirector).where(
            LabDirector.user_id == current_user.user_id,
            LabDirector.lab_id == lab_id,
        )
    )
    if dir_result.scalar_one_or_none() is None:
        raise HTTPException(status_code=403, detail="Only the lab director can reject extensions")

    assignment.extension_approved = False
    assignment.extension_requested = False
    assignment.extension_decided_at = datetime.now(timezone.utc)
    await db.commit()
    return {"detail": "Extension rejected"}
