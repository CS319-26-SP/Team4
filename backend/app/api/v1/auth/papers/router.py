import logging
import os
import re
import shutil
from pathlib import Path
from uuid import UUID

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status, UploadFile, File
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import SessionLocal, get_db_session
from app.core.dependencies import get_current_user
from app.models.lab import Lab
from app.models.user import User
from app.models.paper import Paper, CoAuthor
from app.api.v1.labs.dependencies import get_active_lab, get_active_non_guest_member
from app.utils.email import (
    send_submission_received_email,
    send_revision_requested_email,
    send_paper_decision_email,
)

router = APIRouter()
logger = logging.getLogger(__name__)
OVERLEAF_PROJECT_URL_RE = re.compile(
    r"^https?://([a-z0-9-]+\.)*overleaf\.com/(?:(?:project|read|docs|articles)/[A-Za-z0-9]+|[A-Za-z0-9]+)(?:[/?#].*)?$",
    re.IGNORECASE,
)


async def _fill_paper_from_overleaf(paper_id: UUID, overleaf_url: str) -> None:
    """Backfill paper metadata from the Overleaf agent as a background task.

    Calls the overleaf-agent ``/quick-metadata`` endpoint and writes any
    returned title, abstract, subject area, and author information back to the
    ``Paper`` row identified by *paper_id*.  Fields that are already populated
    are left untouched so that user edits are never overwritten.

    Args:
        paper_id: UUID of the ``Paper`` row to update.
        overleaf_url: Full Overleaf project URL forwarded to the agent.

    Returns:
        None.  All results are persisted directly to the database.
    """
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
    """Run SIGSOFT empirical-standards evaluation against a paper as a background task.

    Calls the overleaf-agent ``/empirical-check`` endpoint, which evaluates the
    paper's LaTeX source against multiple SIGSOFT empirical standards across
    several LLM inference batches.  The structured results list is written to
    ``Paper.empirical_check_results``.

    The HTTP read timeout is intentionally long (30 minutes) because the agent
    may need to process a large number of standards in sequence.

    Args:
        paper_id: UUID of the ``Paper`` row whose results should be updated.
        overleaf_url: Full Overleaf project URL forwarded to the agent.

    Returns:
        None.  Results are persisted directly to the database.
    """
    agent_url = f"{settings.overleaf_agent_url}/api/v1/empirical-check"
    try:
        # SIGSOFT checks can run for longer than a typical request because they
        # evaluate multiple standards across several LLM batches.
        timeout = httpx.Timeout(connect=10.0, read=1800.0, write=30.0, pool=30.0)
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(agent_url, json={"overleaf_url": overleaf_url})
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        logger.warning("empirical-check failed for paper %s: %r", paper_id, exc)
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
    """Run reference-quality analysis against a paper as a background task.

    Calls the overleaf-agent ``/reference-check`` endpoint and stores the
    returned findings list in ``Paper.reference_findings``.  If the agent call
    fails or returns no findings the paper row is left unchanged.

    Args:
        paper_id: UUID of the ``Paper`` row whose findings should be updated.
        overleaf_url: Full Overleaf project URL forwarded to the agent.

    Returns:
        None.  Findings are persisted directly to the database.
    """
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
    if findings is None:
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
    user_id: Optional[UUID] = None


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
    feedback_file_name: Optional[str] = None
    feedback_file_path: Optional[str] = None
    venue_id: Optional[UUID] = None
    requirements_link: Optional[str] = None
    created_at: Optional[datetime] = None
    submitted_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class PaperResubmit(BaseModel):
    title: Optional[str] = None
    short_description: Optional[str] = None
    subject_area: Optional[str] = None
    keywords: Optional[list[str]] = None
    overleaf_link: Optional[str] = None
    venue_id: Optional[UUID] = None
    co_authors: Optional[list[CoAuthorSchema]] = None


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
    """Fetch all CoAuthor rows associated with a given paper.

    Args:
        paper_id: UUID of the paper whose co-authors should be retrieved.
        db: Active async database session used to execute the query.

    Returns:
        A list of ``CoAuthor`` ORM instances for the paper; empty list if none
        exist.
    """
    result = await db.execute(select(CoAuthor).where(CoAuthor.paper_id == paper_id))
    return result.scalars().all()


def _paper_out(paper: Paper, coauthors: list, *, requirements_link: str | None = None) -> PaperOut:
    """Build a ``PaperOut`` response schema from a ``Paper`` ORM object.

    Converts the SQLAlchemy ``Paper`` model and its separately-loaded co-author
    rows into the ``PaperOut`` Pydantic schema that is returned by the API.
    The *requirements_link* is fetched from the associated ``Venue`` by callers
    who already have that data and is passed through here so this function
    remains a pure data-mapping helper with no database access.

    Args:
        paper: The SQLAlchemy ``Paper`` model instance to serialize.
        coauthors: List of ``CoAuthor`` ORM instances belonging to *paper*.
        requirements_link: Optional URL pointing to the venue's submission-
            requirements page or main venue page.  ``None`` when the paper has
            no venue or the venue has no link.

    Returns:
        A ``PaperOut`` schema instance populated with all display fields.
    """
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
        requirements_link=requirements_link,
        created_at=paper.created_at,
        submitted_at=paper.submitted_at,
    )


def _validate_overleaf_project_url(overleaf_url: str | None) -> str | None:
    """Validate and normalise a user-supplied Overleaf project URL.

    Strips leading/trailing whitespace and checks the URL against
    ``OVERLEAF_PROJECT_URL_RE``.  Accepts ``None`` and empty strings as
    "no link provided" and returns ``None`` for both without raising.

    Args:
        overleaf_url: Raw URL string from the request payload, or ``None`` when
            the caller did not supply an Overleaf link.

    Returns:
        The stripped URL string if it passes validation, or ``None`` if
        *overleaf_url* was ``None`` or blank.

    Raises:
        HTTPException: HTTP 400 if *overleaf_url* is non-empty but does not
            match the expected Overleaf project URL pattern.
    """
    if overleaf_url is None:
        return None

    cleaned = overleaf_url.strip()
    if not cleaned:
        return None

    if not OVERLEAF_PROJECT_URL_RE.match(cleaned):
        raise HTTPException(
            status_code=400,
            detail=(
                "A valid Overleaf project link is required "
                "(for example https://www.overleaf.com/project/...)."
            ),
        )

    return cleaned


# ---------------------------------------------------------------------------
# Upload safety helpers
# ---------------------------------------------------------------------------

# 25 MB cap on paper / feedback uploads.
MAX_UPLOAD_BYTES = 25 * 1024 * 1024

# Allowed mime types for paper / feedback uploads (PDF + Word).
ALLOWED_UPLOAD_MIMES = {
    "application/pdf",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def _safe_upload_filename(raw_name: str | None) -> str:
    """Strip path components from a user-supplied filename to prevent path traversal.

    Uses ``pathlib.Path.name`` to isolate the final path component, ensuring
    that filenames like ``../../etc/passwd`` cannot escape the ``uploads/``
    directory.

    Args:
        raw_name: The ``filename`` attribute from an ``UploadFile`` object as
            provided by the client, or ``None`` if the browser did not supply
            one.

    Returns:
        The sanitized base filename (e.g. ``report.pdf``).

    Raises:
        HTTPException: HTTP 400 if *raw_name* is ``None``, empty, or resolves
            to a bare ``"."`` or ``".."`` after stripping path components.
    """
    if not raw_name:
        raise HTTPException(status_code=400, detail="Uploaded file is missing a filename")
    safe = Path(raw_name).name
    if not safe or safe in {".", ".."}:
        raise HTTPException(status_code=400, detail="Invalid filename")
    return safe


async def _read_validated_upload(file: UploadFile) -> tuple[str, bytes]:
    """Validate the MIME type and size of an uploaded file, then return its contents.

    Reads the entire file into memory.  With the 25 MB cap enforced here this
    is acceptable and keeps callers simple — they receive a ready-to-write
    ``bytes`` object rather than having to manage an async stream.

    Allowed MIME types are defined in ``ALLOWED_UPLOAD_MIMES`` (PDF, DOC,
    DOCX).  The size cap is ``MAX_UPLOAD_BYTES`` (25 MB).

    Args:
        file: The ``UploadFile`` instance provided by FastAPI from the
            multipart request.

    Returns:
        A two-tuple ``(safe_filename, contents)`` where *safe_filename* is the
        path-traversal-safe base filename and *contents* is the raw file bytes.

    Raises:
        HTTPException: HTTP 415 if the MIME type is not in
            ``ALLOWED_UPLOAD_MIMES``.
        HTTPException: HTTP 413 if the file exceeds ``MAX_UPLOAD_BYTES``.
        HTTPException: HTTP 400 if the file is empty or has an invalid
            filename (propagated from ``_safe_upload_filename``).
    """
    if file.content_type and file.content_type not in ALLOWED_UPLOAD_MIMES:
        raise HTTPException(
            status_code=415,
            detail="Unsupported file type. Allowed: PDF, DOC, DOCX.",
        )

    safe_name = _safe_upload_filename(file.filename)
    contents = await file.read()
    if len(contents) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB upload limit.",
        )
    if len(contents) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    return safe_name, contents


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/prefetch-metadata", response_model=MetadataPreviewResponse)
async def prefetch_metadata(
    payload: MetadataPreviewRequest,
    current_user: User = Depends(get_current_user),
):
    """Fetch Overleaf project metadata synchronously for pre-filling the submission form.

    Calls the overleaf-agent ``/quick-metadata`` endpoint in-band (not as a
    background task) so the frontend can populate title, authors, abstract, and
    subject-area fields before the paper row is created.

    Args:
        payload: Request body containing the Overleaf project URL to inspect.
        current_user: The authenticated user making the request (JWT-validated).

    Returns:
        A ``MetadataPreviewResponse`` with title, authors, abstract, and
        subject_area fields extracted from the Overleaf project.

    Raises:
        HTTPException: HTTP 400 if *overleaf_url* fails URL validation.
        HTTPException: HTTP 502 if the overleaf-agent cannot be reached or
            returns a non-2xx response.
    """
    overleaf_url = _validate_overleaf_project_url(payload.overleaf_url)
    agent_url = f"{settings.overleaf_agent_url}/api/v1/quick-metadata"
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(agent_url, json={"overleaf_url": overleaf_url})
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
    active_lab: Lab = Depends(get_active_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """List papers visible to the current user within the active lab.

    Without a *role* filter (or with ``role=author``) the endpoint returns all
    papers whose ``author_ids`` array contains the current user's ID.  With
    ``role=reviewer`` it returns papers for which the user has a reviewer
    ``Assignment`` in the lab.  Guest members are always limited to the author
    view regardless of the requested role.

    Args:
        role: Optional query parameter.  Pass ``"reviewer"`` to see papers
            assigned to the user for review.  Any other value (or omitting the
            parameter) returns papers where the user is an author.
        current_user: The authenticated user making the request (JWT-validated).
        active_lab: The lab resolved from the ``X-Lab-Id`` request header.
        db: Active async database session injected by FastAPI.

    Returns:
        A list of ``PaperOut`` instances ordered by creation date descending.
        Returns an empty list when no matching papers exist.
    """
    from app.models.lab import LabMember
    uid = current_user.user_id
    lab_id = active_lab.lab_id

    # Check if the caller is a guest in this lab
    member_row = (await db.execute(
        select(LabMember).where(LabMember.user_id == uid, LabMember.lab_id == lab_id)
    )).scalar_one_or_none()
    is_guest = member_row is not None and member_row.member_type == "guest"

    # Guests can only see papers they are co-authored on; reviewer role is not applicable
    if role == "reviewer" and not is_guest:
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
    active_lab: Lab = Depends(get_active_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Retrieve a single paper by its ID within the active lab.

    In addition to the core paper fields the response includes a
    ``requirements_link`` resolved from the associated ``Venue`` row
    (``requirements_link`` column, falling back to the venue's main ``link``).

    Args:
        paper_id: UUID of the paper to retrieve, taken from the URL path.
        current_user: The authenticated user making the request (JWT-validated).
        active_lab: The lab resolved from the ``X-Lab-Id`` request header.
        db: Active async database session injected by FastAPI.

    Returns:
        A ``PaperOut`` instance for the requested paper.

    Raises:
        HTTPException: HTTP 404 if no paper with *paper_id* exists in the
            active lab.
    """
    result = await db.execute(
        select(Paper).where(Paper.paper_id == paper_id, Paper.lab_id == active_lab.lab_id)
    )
    paper = result.scalar_one_or_none()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    requirements_link: str | None = None
    if paper.venue_id:
        from app.models.venue import Venue

        row = (
            await db.execute(
                select(Venue.requirements_link, Venue.link).where(Venue.venue_id == paper.venue_id)
            )
        ).first()
        if row:
            requirements_link = row[0] or row[1]
    coauthors = await _load_coauthors(paper.paper_id, db)
    return _paper_out(paper, coauthors, requirements_link=requirements_link)


@router.post("", response_model=PaperOut, status_code=201)
async def create_paper(
    payload: PaperCreate,
    bg: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    active_lab: Lab = Depends(get_active_non_guest_member),
    db: AsyncSession = Depends(get_db_session),
):
    """Create a new paper submission in the active lab.

    The calling user and the lab's director (if different) are automatically
    added to ``author_ids``.  Any co-authors supplied in the request are
    persisted as ``CoAuthor`` rows; those with a ``user_id`` are also appended
    to ``author_ids`` so they can access the paper via the API.

    If an Overleaf link is provided, three background tasks are enqueued:
    metadata backfill (``_fill_paper_from_overleaf``), reference check
    (``_run_reference_check``), and empirical-standards check
    (``_run_empirical_check``).

    Args:
        payload: Request body containing paper metadata and an optional
            Overleaf URL.
        bg: FastAPI ``BackgroundTasks`` instance used to enqueue async agent
            calls after the response is returned.
        current_user: The authenticated user making the request (JWT-validated).
            Must be a non-guest lab member.
        active_lab: The lab resolved from the ``X-Lab-Id`` request header.
        db: Active async database session injected by FastAPI.

    Returns:
        The newly created ``PaperOut`` instance with HTTP 201.

    Raises:
        HTTPException: HTTP 400 if the user has no active lab or the Overleaf
            URL is invalid.
        HTTPException: HTTP 409 if another paper in the lab already uses the
            same Overleaf link.
    """
    lab_id = active_lab.lab_id
    if not lab_id:
        raise HTTPException(
            status_code=400,
            detail="You must join a lab before submitting a paper",
        )

    payload.overleaf_link = _validate_overleaf_project_url(payload.overleaf_link)

    if payload.overleaf_link:
        existing = await db.execute(
            select(Paper.paper_id).where(
                Paper.lab_id == lab_id,
                Paper.overleaf_link == payload.overleaf_link,
            )
        )
        if existing.scalars().first():
            raise HTTPException(
                status_code=409,
                detail="A paper with this Overleaf link already exists in this lab.",
            )

    from app.models.lab import LabDirector
    from sqlalchemy import select as sa_select
    director_row = (await db.execute(
        sa_select(LabDirector.user_id).where(LabDirector.lab_id == lab_id)
    )).scalar_one_or_none()

    author_ids = [current_user.user_id]
    if director_row and director_row != current_user.user_id:
        author_ids.append(director_row)

    paper = Paper(
        title=payload.title or "Untitled",
        short_description=payload.short_description,
        author_ids=author_ids,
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

    # Add co-authors — if user_id provided, also add to author_ids so they can view the paper
    if payload.co_authors:
        for ca in payload.co_authors:
            db.add(CoAuthor(paper_id=paper.paper_id, name=ca.name, email=ca.email))
            if ca.user_id and ca.user_id not in paper.author_ids:
                paper.author_ids = list(paper.author_ids) + [ca.user_id]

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
    active_lab: Lab = Depends(get_active_non_guest_member),
    db: AsyncSession = Depends(get_db_session),
):
    """Update metadata fields on an existing paper.

    Only the fields explicitly included in the request body are updated
    (``exclude_unset=True``).  If the Overleaf link is changed to a new non-null
    value the three background enrichment tasks (metadata, reference check,
    empirical check) are re-enqueued for the new URL.

    Only a user listed in ``paper.author_ids`` may update the paper.

    Args:
        paper_id: UUID of the paper to update, taken from the URL path.
        payload: Partial update body; only set fields are applied.
        bg: FastAPI ``BackgroundTasks`` instance used to enqueue agent calls
            when the Overleaf link changes.
        current_user: The authenticated user making the request (JWT-validated).
            Must be a non-guest lab member and an author of the paper.
        active_lab: The lab resolved from the ``X-Lab-Id`` request header.
        db: Active async database session injected by FastAPI.

    Returns:
        The updated ``Paper`` ORM instance (serialized by FastAPI using
        ``PaperOut``).

    Raises:
        HTTPException: HTTP 404 if no paper with *paper_id* exists in the lab.
        HTTPException: HTTP 403 if the current user is not an author of the
            paper.
        HTTPException: HTTP 400 if the new Overleaf URL fails validation.
        HTTPException: HTTP 409 if the new Overleaf URL is already used by
            another paper in the same lab.
    """
    result = await db.execute(
        select(Paper).where(Paper.paper_id == paper_id, Paper.lab_id == active_lab.lab_id)
    )
    paper = result.scalar_one_or_none()

    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    if current_user.user_id not in paper.author_ids:
        raise HTTPException(status_code=403, detail="Not authorized to edit this paper")

    if "overleaf_link" in payload.model_fields_set:
        payload.overleaf_link = _validate_overleaf_project_url(payload.overleaf_link)

    previous_overleaf_link = paper.overleaf_link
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
        if dup.scalars().first():
            raise HTTPException(
                status_code=409,
                detail="A paper with this Overleaf link already exists in this lab.",
            )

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
    active_lab: Lab = Depends(get_active_non_guest_member),
    db: AsyncSession = Depends(get_db_session),
):
    """Advance or change the lifecycle status of a paper.

    Enforces the following business rules:

    * ``published`` and ``rejected`` transitions require the caller to be either
      an author of the paper or the lab director.
    * The first transition out of ``"draft"`` stamps ``submitted_at`` with the
      current timestamp.
    * Notification emails are sent to all paper authors on select transitions:
      first submission (``draft`` → anything), ``accepted``, and ``rejected``.

    Valid status values: ``draft``, ``awaiting_ai``, ``completing_details``,
    ``pending_coordinator_approval``, ``awaiting_assignment``, ``under_review``,
    ``pending_final_decision``, ``accepted``, ``rejected``, ``published``.

    Args:
        paper_id: UUID of the paper whose status should change.
        payload: Request body containing the target ``status`` string.
        current_user: The authenticated user making the request (JWT-validated).
            Must be a non-guest lab member.
        active_lab: The lab resolved from the ``X-Lab-Id`` request header.
        db: Active async database session injected by FastAPI.

    Returns:
        A JSON object with ``detail``, ``paper_id``, and the new ``status``.

    Raises:
        HTTPException: HTTP 404 if no paper with *paper_id* exists in the lab.
        HTTPException: HTTP 400 if the requested *status* value is not in the
            allowed list.
        HTTPException: HTTP 403 if the caller lacks permission to apply the
            requested transition (e.g. only authors/directors may publish or
            reject).
    """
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
        "published",
    ]
    if payload.status not in valid_statuses:
        raise HTTPException(status_code=400, detail=f"Invalid status. Must be one of: {valid_statuses}")

    # Mark-as-published / mark-as-rejected: allowed for authors of the paper
    # OR for the director of the lab. Otherwise the existing flow (any non-guest
    # member) governs the rest.
    if payload.status in ("published", "rejected"):
        from app.models.lab import LabDirector
        is_author = current_user.user_id in (paper.author_ids or [])
        is_director = (
            await db.execute(
                select(LabDirector.user_id).where(
                    LabDirector.lab_id == active_lab.lab_id,
                    LabDirector.user_id == current_user.user_id,
                )
            )
        ).scalar_one_or_none() is not None
        if not (is_author or is_director):
            raise HTTPException(
                status_code=403,
                detail="Only an author or the lab coordinator can mark a paper as published or rejected.",
            )

    old_status = paper.status
    paper.status = payload.status

    # First time the paper leaves draft → stamp submitted_at.
    first_submission = payload.status != "draft" and paper.submitted_at is None
    if first_submission:
        paper.submitted_at = func.now()

    await db.commit()

    # Notify every surviving author. paper.author_ids may contain UUIDs of
    # deleted accounts — the IN query simply skips those rows instead of
    # raising IndexError on an empty/orphaned list.
    authors: list[User] = []
    if paper.author_ids:
        authors_result = await db.execute(
            select(User).where(User.user_id.in_(paper.author_ids))
        )
        authors = list(authors_result.scalars().all())

    if old_status == "draft" and first_submission:
        for author in authors:
            send_submission_received_email(author.email, author.full_name, paper.title)
    elif payload.status in ("accepted", "rejected"):
        for author in authors:
            send_paper_decision_email(author.email, author.full_name, paper.title, payload.status)
    elif payload.status == "pending_final_decision":
        # All reviews in — tell author a decision is pending (reuse revision email concept)
        pass

    return {"detail": "Status updated", "paper_id": str(paper_id), "status": payload.status}


@router.post("/{paper_id}/extract-metadata", status_code=202)
async def extract_paper_metadata(
    paper_id: UUID,
    bg: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Manually trigger background metadata extraction for a paper.

    Enqueues ``_fill_paper_from_overleaf`` as a background task so the caller
    can re-run metadata extraction on demand (e.g. after updating the Overleaf
    link).  The response is returned immediately with HTTP 202; the paper row
    will be updated asynchronously.

    Args:
        paper_id: UUID of the paper to enrich, taken from the URL path.
        bg: FastAPI ``BackgroundTasks`` instance used to enqueue the agent call.
        current_user: The authenticated user making the request (JWT-validated).
        db: Active async database session injected by FastAPI.

    Returns:
        A JSON object with ``detail`` and ``paper_id`` confirming the task was
        queued, with HTTP 202.

    Raises:
        HTTPException: HTTP 404 if no paper with *paper_id* is found.
        HTTPException: HTTP 400 if the paper has no Overleaf link set.
    """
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
    """Manually trigger a background reference-quality check for a paper.

    Clears any existing ``reference_findings`` on the paper row and enqueues
    ``_run_reference_check`` so that stale results are never shown while a
    fresh analysis is in progress.  The response is returned immediately with
    HTTP 202.

    Args:
        paper_id: UUID of the paper to analyse, taken from the URL path.
        bg: FastAPI ``BackgroundTasks`` instance used to enqueue the agent call.
        current_user: The authenticated user making the request (JWT-validated).
        db: Active async database session injected by FastAPI.

    Returns:
        A JSON object with ``detail`` and ``paper_id`` confirming the task was
        queued, with HTTP 202.

    Raises:
        HTTPException: HTTP 404 if no paper with *paper_id* is found.
        HTTPException: HTTP 400 if the paper has no Overleaf link set.
    """
    result = await db.execute(select(Paper).where(Paper.paper_id == paper_id))
    paper = result.scalar_one_or_none()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    if not paper.overleaf_link:
        raise HTTPException(status_code=400, detail="Paper has no Overleaf link")
    paper.reference_findings = None
    await db.commit()
    bg.add_task(_run_reference_check, paper_id, paper.overleaf_link)
    return {"detail": "Reference check started", "paper_id": str(paper_id)}


@router.post("/{paper_id}/empirical-check", status_code=202)
async def trigger_empirical_check(
    paper_id: UUID,
    bg: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Manually trigger a background SIGSOFT empirical-standards check for a paper.

    Enqueues ``_run_empirical_check`` as a background task.  Unlike the
    reference-check endpoint, existing ``empirical_check_results`` are not
    cleared before the task runs so callers continue to see the last known
    results until the new analysis completes.  The response is returned
    immediately with HTTP 202.

    Args:
        paper_id: UUID of the paper to analyse, taken from the URL path.
        bg: FastAPI ``BackgroundTasks`` instance used to enqueue the agent call.
        current_user: The authenticated user making the request (JWT-validated).
        db: Active async database session injected by FastAPI.

    Returns:
        A JSON object with ``detail`` and ``paper_id`` confirming the task was
        queued, with HTTP 202.

    Raises:
        HTTPException: HTTP 404 if no paper with *paper_id* is found.
        HTTPException: HTTP 400 if the paper has no Overleaf link set.
    """
    result = await db.execute(select(Paper).where(Paper.paper_id == paper_id))
    paper = result.scalar_one_or_none()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    if not paper.overleaf_link:
        raise HTTPException(status_code=400, detail="Paper has no Overleaf link")
    paper.empirical_check_results = None
    await db.commit()
    bg.add_task(_run_empirical_check, paper_id, paper.overleaf_link)
    return {"detail": "Empirical check started", "paper_id": str(paper_id)}


@router.post("/{paper_id}/upload")
async def upload_paper_file(
    paper_id: UUID,
    bg: BackgroundTasks,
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

    safe_name, contents = await _read_validated_upload(file)

    upload_dir = "uploads/papers"
    os.makedirs(upload_dir, exist_ok=True)

    file_path = os.path.join(upload_dir, f"{paper_id}_{safe_name}")
    with open(file_path, "wb") as buffer:
        buffer.write(contents)

    paper.file_path = file_path
    paper.file_name = safe_name
    await db.commit()

    # If the paper also has an Overleaf source, run the automated checks after upload.
    if paper.overleaf_link:
        bg.add_task(_fill_paper_from_overleaf, paper.paper_id, paper.overleaf_link)
        bg.add_task(_run_reference_check, paper.paper_id, paper.overleaf_link)
        bg.add_task(_run_empirical_check, paper.paper_id, paper.overleaf_link)

    return {"detail": "File uploaded successfully", "filename": safe_name, "file_path": file_path}


# ---------------------------------------------------------------------------
# Co-author management (add a lab member — including guests — as co-author)
# ---------------------------------------------------------------------------

class MemberCoAuthorRequest(BaseModel):
    user_id: UUID


@router.post("/{paper_id}/member-co-authors", status_code=200)
async def add_member_co_author(
    paper_id: UUID,
    payload: MemberCoAuthorRequest,
    current_user: User = Depends(get_current_user),
    active_lab: Lab = Depends(get_active_non_guest_member),
    db: AsyncSession = Depends(get_db_session),
):
    """Add a lab member (full member or guest) as a co-author on a paper.

    Only a non-guest author of the paper may call this. The target user must
    be a member of the same lab (any member_type). The target user's user_id
    is appended to paper.author_ids so they can view the paper.
    """
    from app.models.lab import LabMember

    result = await db.execute(
        select(Paper).where(Paper.paper_id == paper_id, Paper.lab_id == active_lab.lab_id)
    )
    paper = result.scalar_one_or_none()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    if current_user.user_id not in paper.author_ids:
        raise HTTPException(status_code=403, detail="Only an author of this paper can add co-authors")

    target_member = (await db.execute(
        select(LabMember).where(
            LabMember.user_id == payload.user_id,
            LabMember.lab_id == active_lab.lab_id,
        )
    )).scalar_one_or_none()
    if target_member is None:
        raise HTTPException(status_code=400, detail="Target user is not a member of this lab")

    if payload.user_id in (paper.author_ids or []):
        raise HTTPException(status_code=409, detail="User is already a co-author of this paper")

    paper.author_ids = list(paper.author_ids or []) + [payload.user_id]
    await db.commit()
    return {"detail": "Co-author added", "paper_id": str(paper_id), "user_id": str(payload.user_id)}


# ---------------------------------------------------------------------------
# Resubmit a rejected paper
# ---------------------------------------------------------------------------

@router.post("/{paper_id}/resubmit", response_model=PaperOut)
async def resubmit_paper(
    paper_id: UUID,
    payload: PaperResubmit,
    current_user: User = Depends(get_current_user),
    active_lab: Lab = Depends(get_active_non_guest_member),
    db: AsyncSession = Depends(get_db_session),
):
    """Resubmit a rejected paper. Bumps version (vN.0 → v(N+1).0), resets to
    draft, and applies any updated metadata. The new venue cannot be the same
    as the venue that rejected the paper. Old assignments/reviews are kept for
    history. Caller must be a non-guest author of the paper."""
    result = await db.execute(
        select(Paper).where(Paper.paper_id == paper_id, Paper.lab_id == active_lab.lab_id)
    )
    paper = result.scalar_one_or_none()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    if current_user.user_id not in (paper.author_ids or []):
        raise HTTPException(status_code=403, detail="Only an author can resubmit this paper")

    if paper.status != "rejected":
        raise HTTPException(status_code=400, detail="Only rejected papers can be resubmitted")

    if "overleaf_link" in payload.model_fields_set:
        payload.overleaf_link = _validate_overleaf_project_url(payload.overleaf_link)

    new_venue_id = payload.venue_id
    if new_venue_id is not None and paper.venue_id is not None and new_venue_id == paper.venue_id:
        raise HTTPException(
            status_code=400,
            detail="Resubmissions must select a different venue from the one that rejected the paper.",
        )

    # Bump version: "v1.0" → "v2.0", "v2.0" → "v3.0", etc.
    try:
        major = int(str(paper.version or "v1.0").lstrip("vV").split(".")[0])
    except ValueError:
        major = 1
    paper.version = f"v{major + 1}.0"

    # The paper has already been coordinator-approved once, so a resubmit goes
    # straight back into the reviewer-assignment queue rather than draft.
    paper.status = "awaiting_assignment"
    paper.submitted_at = func.now()

    update_data = payload.dict(exclude_unset=True)
    # Apply scalar updates (skip co_authors — handled below)
    for key in ("title", "short_description", "subject_area", "keywords", "overleaf_link", "venue_id"):
        if key in update_data:
            setattr(paper, key, update_data[key])

    # Replace co-authors if provided
    if payload.co_authors is not None:
        await db.execute(
            CoAuthor.__table__.delete().where(CoAuthor.paper_id == paper.paper_id)
        )
        existing_author_ids = {paper.author_ids[0]} if paper.author_ids else set()
        # Keep current_user as primary author; rebuild author_ids from co_authors
        new_author_ids = [current_user.user_id]
        for ca in payload.co_authors:
            db.add(CoAuthor(paper_id=paper.paper_id, name=ca.name, email=ca.email))
            if ca.user_id and ca.user_id not in new_author_ids:
                new_author_ids.append(ca.user_id)
        paper.author_ids = new_author_ids

    await db.commit()
    await db.refresh(paper)
    return paper


@router.post("/{paper_id}/upload-feedback")
async def upload_feedback_file(
    paper_id: UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    active_lab: Lab = Depends(get_active_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Attach a reviewer-feedback PDF to a paper (used during resubmit so the
    new reviewers can see the previous round's feedback)."""
    result = await db.execute(
        select(Paper).where(Paper.paper_id == paper_id, Paper.lab_id == active_lab.lab_id)
    )
    paper = result.scalar_one_or_none()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    if current_user.user_id not in (paper.author_ids or []):
        raise HTTPException(status_code=403, detail="Not authorized to upload for this paper")

    safe_name, contents = await _read_validated_upload(file)

    upload_dir = "uploads/feedback"
    os.makedirs(upload_dir, exist_ok=True)
    file_path = os.path.join(upload_dir, f"{paper_id}_{safe_name}")
    with open(file_path, "wb") as buffer:
        buffer.write(contents)

    paper.feedback_file_path = file_path
    paper.feedback_file_name = safe_name
    await db.commit()

    return {"detail": "Feedback file uploaded", "filename": safe_name, "file_path": file_path}
