import logging
import shutil
import os
from uuid import UUID

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status, UploadFile, File
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import SessionLocal, get_db_session
from app.core.dependencies import get_current_user
from app.models.user import User
from app.models.paper import Paper, CoAuthor
from app.models.venue import Venue

router = APIRouter()
logger = logging.getLogger(__name__)


async def _fill_paper_from_overleaf(paper_id: UUID, overleaf_url: str) -> None:
    """Background task: call the overleaf-agent metadata endpoint and backfill paper fields."""
    agent_url = f"{settings.overleaf_agent_url}/api/v1/quick-metadata"
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(agent_url, json={"overleaf_url": overleaf_url})
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        logger.warning("overleaf-agent metadata call failed for paper %s: %s", paper_id, exc)
        return

    title: str | None = data.get("title")
    abstract: str | None = data.get("abstract")
    subject_area: str | None = data.get("subject_area")
    raw_authors: list = data.get("authors") or []

    if not any([title, abstract, subject_area, raw_authors]):
        return

    try:
        async with SessionLocal() as db:
            result = await db.execute(select(Paper).where(Paper.paper_id == paper_id))
            paper = result.scalar_one_or_none()
            if paper is None:
                return
            if title and paper.title == "Untitled":
                paper.title = title[:500]
            if abstract and not paper.short_description:
                paper.short_description = abstract
            if subject_area and not paper.subject_area:
                paper.subject_area = subject_area[:255]
            for entry in raw_authors:
                if isinstance(entry, dict):
                    name = (entry.get("name") or "").strip()
                    email = (entry.get("email") or "").strip()
                else:
                    name = str(entry).strip()
                    email = ""
                if name:
                    db.add(CoAuthor(paper_id=paper_id, name=name[:255], email=email[:255]))
            await db.commit()
            logger.info("Metadata backfilled for paper %s", paper_id)
    except Exception as exc:
        logger.warning("DB backfill failed for paper %s: %s", paper_id, exc)


async def _run_empirical_check(paper_id: UUID, overleaf_url: str) -> None:
    """Background task: call agent /empirical-check and store results in DB."""
    agent_url = f"{settings.overleaf_agent_url}/api/v1/empirical-check"
    try:
        async with httpx.AsyncClient(timeout=600.0) as client:
            resp = await client.post(agent_url, json={"overleaf_url": overleaf_url})
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        logger.warning("empirical-check failed for paper %s: %s", paper_id, exc)
        return
    results = data.get("results")
    if results is None:
        return
    try:
        async with SessionLocal() as db:
            result = await db.execute(select(Paper).where(Paper.paper_id == paper_id))
            paper = result.scalar_one_or_none()
            if paper is None:
                return
            paper.empirical_check_results = results
            await db.commit()
            logger.info("Empirical check stored for paper %s (%d standards)", paper_id, len(results))
    except Exception as exc:
        logger.warning("DB empirical_check_results write failed for paper %s: %s", paper_id, exc)


async def _run_reference_check(paper_id: UUID, overleaf_url: str) -> None:
    """Background task: call agent /reference-check and store findings in DB."""
    agent_url = f"{settings.overleaf_agent_url}/api/v1/reference-check"
    try:
        async with httpx.AsyncClient(timeout=300.0) as client:
            resp = await client.post(agent_url, json={"overleaf_url": overleaf_url})
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        logger.warning("reference-check failed for paper %s: %s", paper_id, exc)
        return
    findings = data.get("findings")
    if not findings:
        return
    try:
        async with SessionLocal() as db:
            result = await db.execute(select(Paper).where(Paper.paper_id == paper_id))
            paper = result.scalar_one_or_none()
            if paper is None:
                return
            paper.reference_findings = findings
            await db.commit()
            logger.info("Reference findings stored for paper %s (%d entries)", paper_id, len(findings))
    except Exception as exc:
        logger.warning("DB reference_findings write failed for paper %s: %s", paper_id, exc)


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
    title: Optional[str] = None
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
    co_authors: list[CoAuthorSchema] = []
    status: str
    version: str
    subject_area: Optional[str] = None
    keywords: Optional[list[str]] = None
    overleaf_link: Optional[str] = None
    file_name: Optional[str] = None
    file_path: Optional[str] = None
    reference_findings: Optional[list] = None
    empirical_check_results: Optional[list] = None
    created_at: Optional[datetime] = None
    submitted_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class PaperStatusUpdate(BaseModel):
    status: str


class MetadataPreviewRequest(BaseModel):
    overleaf_url: str


class MetadataPreviewResponse(BaseModel):
    title: Optional[str] = None
    authors: list[str] = []
    abstract: Optional[str] = None
    subject_area: Optional[str] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _load_coauthors(paper_id: UUID, db: AsyncSession) -> list:
    result = await db.execute(select(CoAuthor).where(CoAuthor.paper_id == paper_id))
    return result.scalars().all()


def _paper_out(paper: Paper, coauthors: list) -> PaperOut:
    return PaperOut(
        paper_id=paper.paper_id,
        title=paper.title,
        short_description=paper.short_description,
        author_ids=paper.author_ids or [],
        co_authors=[CoAuthorSchema(name=ca.name, email=ca.email) for ca in coauthors],
        status=paper.status,
        version=paper.version,
        subject_area=paper.subject_area,
        keywords=paper.keywords,
        overleaf_link=paper.overleaf_link,
        file_name=paper.file_name,
        file_path=paper.file_path,
        reference_findings=paper.reference_findings,
        empirical_check_results=paper.empirical_check_results,
        created_at=paper.created_at,
        submitted_at=paper.submitted_at,
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/prefetch-metadata", response_model=MetadataPreviewResponse)
async def prefetch_metadata(
    payload: MetadataPreviewRequest,
    current_user: User = Depends(get_current_user),
):
    """Call the agent's quick-metadata endpoint synchronously and return the result.
    Used by the submission form to pre-fill fields before the paper is created.
    """
    agent_url = f"{settings.overleaf_agent_url}/api/v1/quick-metadata"
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(agent_url, json={"overleaf_url": payload.overleaf_url})
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        logger.warning("prefetch-metadata failed: %s", exc)
        raise HTTPException(status_code=502, detail="Could not reach Overleaf agent")
    return MetadataPreviewResponse(
        title=data.get("title"),
        authors=data.get("authors") or [],
        abstract=data.get("abstract"),
        subject_area=data.get("subject_area"),
    )


@router.get("", response_model=list[PaperOut])
async def list_papers(
    role: Optional[str] = Query(None, description="Filter by role: author or reviewer"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """List papers for the current user.

    - role=author  → papers where user is in author_ids
    - role=reviewer → papers where user has an assignment
    - no role → all papers related to user
    """
    uid = current_user.user_id

    if role == "reviewer":
        from app.models.assignment import Assignment
        stmt = (
            select(Paper)
            .join(Assignment, Assignment.paper_id == Paper.paper_id)
            .where(Assignment.reviewer_id == uid)
            .order_by(Paper.created_at.desc())
        )
    else:
        # Default: author papers (user in author_ids)
        stmt = (
            select(Paper)
            .where(Paper.author_ids.contains([uid]))
            .order_by(Paper.created_at.desc())
        )

    result = await db.execute(stmt)
    papers = result.scalars().all()
    if not papers:
        return []
    paper_ids = [p.paper_id for p in papers]
    ca_result = await db.execute(select(CoAuthor).where(CoAuthor.paper_id.in_(paper_ids)))
    ca_by_paper: dict = {}
    for ca in ca_result.scalars().all():
        ca_by_paper.setdefault(ca.paper_id, []).append(ca)
    return [_paper_out(p, ca_by_paper.get(p.paper_id, [])) for p in papers]


@router.get("/{paper_id}", response_model=PaperOut)
async def get_paper(
    paper_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Get a single paper by ID."""
    result = await db.execute(select(Paper).where(Paper.paper_id == paper_id))
    paper = result.scalar_one_or_none()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    coauthors = await _load_coauthors(paper.paper_id, db)
    return _paper_out(paper, coauthors)


@router.post("", response_model=PaperOut, status_code=201)
async def create_paper(
    payload: PaperCreate,
    bg: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Create a new paper (author submission)."""
    from app.models.lab import LabMember

    # Resolve user's lab
    lab_stmt = select(LabMember.lab_id).where(LabMember.user_id == current_user.user_id)
    lab_result = await db.execute(lab_stmt)
    lab_id = lab_result.scalar_one_or_none()
    if not lab_id:
        raise HTTPException(
            status_code=400,
            detail="You must join a lab before submitting a paper",
        )

    paper = Paper(
        title=payload.title or "Untitled",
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

    initial_coauthors = []
    if payload.co_authors:
        result2 = await db.execute(select(CoAuthor).where(CoAuthor.paper_id == paper.paper_id))
        initial_coauthors = result2.scalars().all()

    if payload.overleaf_link:
        bg.add_task(_fill_paper_from_overleaf, paper.paper_id, payload.overleaf_link)
        bg.add_task(_run_reference_check, paper.paper_id, payload.overleaf_link)
        bg.add_task(_run_empirical_check, paper.paper_id, payload.overleaf_link)

    return _paper_out(paper, initial_coauthors)


@router.put("/{paper_id}", response_model=PaperOut)
async def update_paper(
    paper_id: UUID,
    payload: PaperUpdate,
    bg: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Update paper details."""
    result = await db.execute(select(Paper).where(Paper.paper_id == paper_id))
    paper = result.scalar_one_or_none()
    
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
        
    if current_user.user_id not in paper.author_ids:
        raise HTTPException(status_code=403, detail="Not authorized to edit this paper")

    previous_overleaf_link = paper.overleaf_link
    update_data = payload.dict(exclude_unset=True)
    for key, value in update_data.items():
        setattr(paper, key, value)

    await db.commit()
    await db.refresh(paper)

    # If Overleaf link was newly set or changed, kick off background enrichments.
    if payload.overleaf_link and payload.overleaf_link != previous_overleaf_link:
        bg.add_task(_fill_paper_from_overleaf, paper.paper_id, payload.overleaf_link)
        bg.add_task(_run_reference_check, paper.paper_id, payload.overleaf_link)
        bg.add_task(_run_empirical_check, paper.paper_id, payload.overleaf_link)
    return paper


@router.patch("/{paper_id}/status")
async def update_paper_status(
    paper_id: UUID,
    payload: PaperStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Update paper status (submit, accept, reject, etc.)."""
    result = await db.execute(select(Paper).where(Paper.paper_id == paper_id))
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

    paper.status = payload.status
    # First time the paper leaves draft → stamp submitted_at.
    if payload.status != "draft" and paper.submitted_at is None:
        paper.submitted_at = func.now()

    await db.commit()
    return {"detail": "Status updated", "paper_id": str(paper_id), "status": payload.status}


@router.post("/{paper_id}/extract-metadata", status_code=202)
async def extract_paper_metadata(
    paper_id: UUID,
    bg: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Trigger background Overleaf metadata extraction for a paper."""
    result = await db.execute(select(Paper).where(Paper.paper_id == paper_id))
    paper = result.scalar_one_or_none()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    if not paper.overleaf_link:
        raise HTTPException(status_code=400, detail="Paper has no Overleaf link")
    bg.add_task(_fill_paper_from_overleaf, paper_id, paper.overleaf_link)
    return {"detail": "Metadata extraction started", "paper_id": str(paper_id)}


@router.post("/{paper_id}/check-references", status_code=202)
async def trigger_reference_check(
    paper_id: UUID,
    bg: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Trigger background reference check for a paper."""
    result = await db.execute(select(Paper).where(Paper.paper_id == paper_id))
    paper = result.scalar_one_or_none()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    if not paper.overleaf_link:
        raise HTTPException(status_code=400, detail="Paper has no Overleaf link")
    bg.add_task(_run_reference_check, paper_id, paper.overleaf_link)
    return {"detail": "Reference check started", "paper_id": str(paper_id)}


@router.post("/{paper_id}/empirical-check", status_code=202)
async def trigger_empirical_check(
    paper_id: UUID,
    bg: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Trigger background SIGSOFT empirical standards check for a paper."""
    result = await db.execute(select(Paper).where(Paper.paper_id == paper_id))
    paper = result.scalar_one_or_none()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    if not paper.overleaf_link:
        raise HTTPException(status_code=400, detail="Paper has no Overleaf link")
    bg.add_task(_run_empirical_check, paper_id, paper.overleaf_link)
    return {"detail": "Empirical check started", "paper_id": str(paper_id)}


@router.post("/{paper_id}/upload")
async def upload_paper_file(
    paper_id: UUID,
    bg: BackgroundTasks,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Upload a PDF or document for a specific paper."""
    # Verify paper exists and belongs to user
    result = await db.execute(select(Paper).where(Paper.paper_id == paper_id))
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

    # If the paper also has an Overleaf source, run the automated checks after upload.
    if paper.overleaf_link:
        bg.add_task(_fill_paper_from_overleaf, paper.paper_id, paper.overleaf_link)
        bg.add_task(_run_reference_check, paper.paper_id, paper.overleaf_link)
        bg.add_task(_run_empirical_check, paper.paper_id, paper.overleaf_link)
    
    return {"detail": "File uploaded successfully", "filename": file.filename, "file_path": file_path}
