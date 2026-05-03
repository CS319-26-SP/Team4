from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from typing import Optional
from uuid import UUID
from datetime import datetime

from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.models.user import User
from app.models.assignment import Assignment
from app.models.paper import Paper
from app.models.review import Review
from app.utils.email import send_review_submitted_email

router = APIRouter()


class ReviewCreate(BaseModel):
    score: int
    comments: Optional[str] = None
    confidential_remarks: Optional[str] = None
    recommendation: str  # "accept", "reject", "revision"


class ReviewOut(BaseModel):
    review_id: UUID
    assignment_id: UUID
    score: int
    comments: Optional[str] = None
    confidential_remarks: Optional[str] = None
    recommendation: str
    submitted_at: Optional[datetime] = None

    class Config:
        from_attributes = True


@router.post("/{assignment_id}/review", response_model=ReviewOut, status_code=201)
async def submit_review(
    assignment_id: UUID,
    payload: ReviewCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Submit a review for an accepted assignment.

    Creates a new :class:`~app.models.review.Review` record linked to the
    given assignment.  The assignment must have been explicitly accepted by the
    caller before a review can be submitted, and only one review per assignment
    is permitted.

    After the review is persisted, a notification email is dispatched to every
    surviving author of the paper (author accounts deleted after submission
    are silently skipped).

    Args:
        assignment_id: UUID of the assignment being reviewed.  The assignment
            must belong to the currently authenticated user.
        payload: The request body containing the numeric ``score``,
            ``recommendation`` (``"accept"``, ``"reject"``, or ``"revision"``),
            optional ``comments``, and optional ``confidential_remarks``.
        current_user: The authenticated reviewer, injected by
            :func:`~app.core.dependencies.get_current_user`.
        db: An async SQLAlchemy session, injected by
            :func:`~app.core.db.get_db_session`.

    Returns:
        The created :class:`ReviewOut` object with HTTP 201.

    Raises:
        HTTPException: 400 if the assignment has not been accepted yet.
        HTTPException: 404 if the assignment does not exist or does not
            belong to the current user.
        HTTPException: 409 if a review has already been submitted for this
            assignment.
    """
    result = await db.execute(
        select(Assignment).where(
            Assignment.assignment_id == assignment_id,
            Assignment.reviewer_id == current_user.user_id,
        )
    )
    assignment = result.scalar_one_or_none()
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")
    if assignment.accepted is not True:
        raise HTTPException(status_code=400, detail="Assignment must be accepted before submitting a review")

    # Check if a review already exists for this assignment
    existing = await db.execute(
        select(Review).where(Review.assignment_id == assignment_id)
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="A review has already been submitted for this assignment")

    review = Review(
        assignment_id=assignment_id,
        score=payload.score,
        comments=payload.comments,
        confidential_remarks=payload.confidential_remarks,
        recommendation=payload.recommendation,
        submitted_at=func.now(),
    )
    db.add(review)
    await db.commit()
    await db.refresh(review)

    # Notify every surviving author. paper.author_ids may carry UUIDs of
    # deleted accounts; the IN query simply skips those.
    paper_result = await db.execute(
        select(Paper).where(Paper.paper_id == assignment.paper_id)
    )
    paper = paper_result.scalar_one_or_none()
    if paper and paper.author_ids:
        authors_result = await db.execute(
            select(User).where(User.user_id.in_(paper.author_ids))
        )
        for author in authors_result.scalars().all():
            send_review_submitted_email(
                author.email, author.full_name, paper.title, payload.recommendation
            )

    return review


@router.get("/{assignment_id}/review", response_model=ReviewOut)
async def get_review(
    assignment_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Retrieve the review submitted for a specific assignment.

    Looks up the :class:`~app.models.review.Review` record associated with the
    given assignment UUID.  Authentication is required but no additional
    ownership check is enforced at this layer — callers should ensure they have
    appropriate access to the assignment before using this endpoint.

    Args:
        assignment_id: UUID of the assignment whose review is requested.
        current_user: The authenticated user making the request, injected by
            :func:`~app.core.dependencies.get_current_user`.
        db: An async SQLAlchemy session, injected by
            :func:`~app.core.db.get_db_session`.

    Returns:
        The :class:`ReviewOut` object for the matching review.

    Raises:
        HTTPException: 404 if no review exists for the given assignment.
    """
    result = await db.execute(
        select(Review).where(Review.assignment_id == assignment_id)
    )
    review = result.scalar_one_or_none()
    if not review:
        raise HTTPException(status_code=404, detail="Review not found")
    return review
