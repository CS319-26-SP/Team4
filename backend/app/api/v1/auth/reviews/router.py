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
    """Submit a review for an assignment."""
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
    """Get the review for a specific assignment."""
    result = await db.execute(
        select(Review).where(Review.assignment_id == assignment_id)
    )
    review = result.scalar_one_or_none()
    if not review:
        raise HTTPException(status_code=404, detail="Review not found")
    return review
