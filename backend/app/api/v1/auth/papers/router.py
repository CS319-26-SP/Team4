from fastapi import APIRouter, Depends, HTTPException, Query, status, UploadFile, File
import shutil
import os
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.models.lab import Lab
from app.models.user import User
from app.models.paper import Paper, CoAuthor
from app.api.v1.labs.dependencies import get_active_lab
from app.utils.email import (
    send_submission_received_email,
    send_revision_requested_email,
    send_paper_decision_email,
)

router = APIRouter()


# ---------------------------------------------------------------------------
# Schemas (inline for simplicity)
# ---------------------------------------------------------------------------
from pydantic import BaseModel, Field
from typing import Optional
from uuid import UUID
from datetime import datetime


class CoAuthorSchema(BaseModel):
    name: str
    email: str


class PaperCreate(BaseModel):
    title: str
    short_description: Optional[str] = None
    subject_area: Optional[str] = None
    keywords: Optional[list[str]] = None
    overleaf_link: Optional[str] = None
    venue_id: Optional[UUID] = None
    paper_type_id: Optional[UUID] = None
    use_ai: bool = False
    co_authors: Optional[list[CoAuthorSchema]] = None  # [{name, email}]


class PaperUpdate(BaseModel):
    title: Optional[str] = None
    short_description: Optional[str] = None
    subject_area: Optional[str] = None
    keywords: Optional[list[str]] = None
    overleaf_link: Optional[str] = None
    venue_id: Optional[UUID] = None
    paper_type_id: Optional[UUID] = None
    use_ai: Optional[bool] = None


class PaperOut(BaseModel):
    paper_id: UUID
    title: str
    short_description: Optional[str] = None
    author_ids: list[UUID] = []
    status: str
    version: str
    subject_area: Optional[str] = None
    keywords: Optional[list[str]] = None
    overleaf_link: Optional[str] = None
    file_name: Optional[str] = None
    file_path: Optional[str] = None
    created_at: Optional[datetime] = None
    submitted_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class PaperStatusUpdate(BaseModel):
    status: str


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("", response_model=list[PaperOut])
async def list_papers(
    role: Optional[str] = Query(None, description="Filter by role: author or reviewer"),
    current_user: User = Depends(get_current_user),
    active_lab: Lab = Depends(get_active_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """List papers for the current user, scoped to the active lab."""
    uid = current_user.user_id
    lab_id = active_lab.lab_id

    if role == "reviewer":
        from app.models.assignment import Assignment
        stmt = (
            select(Paper)
            .join(Assignment, Assignment.paper_id == Paper.paper_id)
            .where(Assignment.reviewer_id == uid, Paper.lab_id == lab_id)
            .order_by(Paper.created_at.desc())
        )
    else:
        stmt = (
            select(Paper)
            .where(Paper.author_ids.contains([uid]), Paper.lab_id == lab_id)
            .order_by(Paper.created_at.desc())
        )

    result = await db.execute(stmt)
    return result.scalars().all()


@router.get("/{paper_id}", response_model=PaperOut)
async def get_paper(
    paper_id: UUID,
    current_user: User = Depends(get_current_user),
    active_lab: Lab = Depends(get_active_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Get a single paper by ID, scoped to the active lab."""
    result = await db.execute(
        select(Paper).where(Paper.paper_id == paper_id, Paper.lab_id == active_lab.lab_id)
    )
    paper = result.scalar_one_or_none()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    return paper


@router.post("", response_model=PaperOut, status_code=201)
async def create_paper(
    payload: PaperCreate,
    current_user: User = Depends(get_current_user),
    active_lab: Lab = Depends(get_active_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Create a new paper (author submission) in the active lab."""
    lab_id = active_lab.lab_id
    if not lab_id:
        raise HTTPException(
            status_code=400,
            detail="You must join a lab before submitting a paper",
        )

    if payload.overleaf_link:
        existing = await db.execute(
            select(Paper.paper_id).where(
                Paper.lab_id == lab_id,
                Paper.overleaf_link == payload.overleaf_link,
            )
        )
        if existing.scalar_one_or_none():
            raise HTTPException(
                status_code=409,
                detail="A paper with this Overleaf link already exists in this lab.",
            )

    paper = Paper(
        title=payload.title,
        short_description=payload.short_description,
        author_ids=[current_user.user_id],
        status="draft",
        subject_area=payload.subject_area,
        keywords=payload.keywords,
        overleaf_link=payload.overleaf_link,
        venue_id=payload.venue_id,
        paper_type_id=payload.paper_type_id,
        use_ai=payload.use_ai,
        lab_id=lab_id,
    )
    db.add(paper)
    await db.flush()  # Ensure paper_id is generated

    # Add co-authors
    if payload.co_authors:
        for ca in payload.co_authors:
            db.add(CoAuthor(paper_id=paper.paper_id, name=ca.name, email=ca.email))

    await db.commit()
    await db.refresh(paper)
    return paper


@router.put("/{paper_id}", response_model=PaperOut)
async def update_paper(
    paper_id: UUID,
    payload: PaperUpdate,
    current_user: User = Depends(get_current_user),
    active_lab: Lab = Depends(get_active_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Update paper details."""
    result = await db.execute(
        select(Paper).where(Paper.paper_id == paper_id, Paper.lab_id == active_lab.lab_id)
    )
    paper = result.scalar_one_or_none()

    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    if current_user.user_id not in paper.author_ids:
        raise HTTPException(status_code=403, detail="Not authorized to edit this paper")

    update_data = payload.dict(exclude_unset=True)

    new_link = update_data.get("overleaf_link")
    if new_link and new_link != paper.overleaf_link:
        dup = await db.execute(
            select(Paper.paper_id).where(
                Paper.lab_id == active_lab.lab_id,
                Paper.overleaf_link == new_link,
                Paper.paper_id != paper.paper_id,
            )
        )
        if dup.scalar_one_or_none():
            raise HTTPException(
                status_code=409,
                detail="A paper with this Overleaf link already exists in this lab.",
            )

    for key, value in update_data.items():
        setattr(paper, key, value)

    await db.commit()
    await db.refresh(paper)
    return paper


@router.patch("/{paper_id}/status")
async def update_paper_status(
    paper_id: UUID,
    payload: PaperStatusUpdate,
    current_user: User = Depends(get_current_user),
    active_lab: Lab = Depends(get_active_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Update paper status (submit, accept, reject, etc.)."""
    result = await db.execute(
        select(Paper).where(Paper.paper_id == paper_id, Paper.lab_id == active_lab.lab_id)
    )
    paper = result.scalar_one_or_none()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    valid_statuses = [
        "draft",
        "awaiting_ai",
        "completing_details",
        "pending_coordinator_approval",
        "awaiting_assignment",
        "under_review",
        "pending_final_decision",
        "accepted",
        "rejected",
    ]
    if payload.status not in valid_statuses:
        raise HTTPException(status_code=400, detail=f"Invalid status. Must be one of: {valid_statuses}")

    old_status = paper.status
    paper.status = payload.status

    # First time the paper leaves draft → stamp submitted_at.
    first_submission = payload.status != "draft" and paper.submitted_at is None
    if first_submission:
        paper.submitted_at = func.now()

    await db.commit()

    # Email notifications
    author_result = await db.execute(
        select(User).where(User.user_id == paper.author_ids[0])
    )
    author = author_result.scalar_one_or_none()
    if author and old_status == "draft" and first_submission:
        send_submission_received_email(author.email, author.full_name, paper.title)
    elif author and payload.status in ("accepted", "rejected"):
        send_paper_decision_email(author.email, author.full_name, paper.title, payload.status)
    elif author and payload.status == "pending_final_decision":
        # All reviews in — tell author a decision is pending (reuse revision email concept)
        pass

    return {"detail": "Status updated", "paper_id": str(paper_id), "status": payload.status}


@router.post("/{paper_id}/upload")
async def upload_paper_file(
    paper_id: UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    active_lab: Lab = Depends(get_active_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Upload a PDF or document for a specific paper."""
    result = await db.execute(
        select(Paper).where(Paper.paper_id == paper_id, Paper.lab_id == active_lab.lab_id)
    )
    paper = result.scalar_one_or_none()

    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    if current_user.user_id not in paper.author_ids:
        raise HTTPException(status_code=403, detail="Not authorized to upload for this paper")

    # Simple local storage for demo purposes
    upload_dir = "uploads/papers"
    os.makedirs(upload_dir, exist_ok=True)
    
    file_path = os.path.join(upload_dir, f"{paper_id}_{file.filename}")
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
        
    # Save file_path to Paper model
    paper.file_path = file_path
    paper.file_name = file.filename
    await db.commit()
    
    return {"detail": "File uploaded successfully", "filename": file.filename, "file_path": file_path}
