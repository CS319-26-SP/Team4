from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel
from uuid import UUID
from typing import Optional
from datetime import datetime
from app.api.v1.labs.dependencies import get_active_lab
from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.models.lab import Lab, LabDirector, LabMember
from app.models.user import User
from app.models.venue import Venue
from app.models.venue_request import VenueRequest

router = APIRouter()


class VenueOut(BaseModel):
    venue_id: UUID
    name: str
    type: Optional[str] = None
    link: Optional[str] = None
    is_ai_recommended: bool = False

    class Config:
        from_attributes = True

class VenueCreate(BaseModel):
    name: str
    type: Optional[str] = None
    link: str
    is_ai_recommended: bool = False


class VenueRequestOut(BaseModel):
    request_id: UUID
    lab_id: UUID
    requested_by: UUID
    requester_name: Optional[str] = None
    requester_email: Optional[str] = None
    name: str
    type: Optional[str] = None
    link: Optional[str] = None
    is_ai_recommended: bool = False
    status: str
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True

@router.get("", response_model=list[VenueOut])
async def list_venues(
    current_user: User = Depends(get_current_user),
    active_lab: Lab = Depends(get_active_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Return all venues belonging to the active lab, ordered alphabetically.

    The active lab is resolved from the ``X-Lab-Id`` request header.  Users
    who are not members of any lab — i.e. those who cannot resolve an active
    lab — receive an empty list (enforced upstream by the ``get_active_lab``
    dependency).

    Args:
        current_user: The JWT-authenticated user making the request.
        active_lab: The lab resolved from the ``X-Lab-Id`` header.
        db: An active async SQLAlchemy session (injected by FastAPI).

    Returns:
        A list of ``VenueOut`` objects for the active lab, sorted by name.
    """
    result = await db.execute(
        select(Venue).where(Venue.lab_id == active_lab.lab_id).order_by(Venue.name)
    )
    return result.scalars().all()

# venue addition (coordinator only)
@router.post("", response_model=VenueOut)
async def create_venue(
    venue_data: VenueCreate,
    current_user: User = Depends(get_current_user),
    active_lab: Lab = Depends(get_active_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Create a new venue and associate it directly with the active lab.

    This endpoint is intended for lab coordinators who have permission to add
    venues without going through the approval workflow.  Regular lab members
    should use ``POST /venues/requests`` instead.

    Args:
        venue_data: The venue fields to create — ``name``, optional ``type``,
            ``link``, and optional ``is_ai_recommended`` flag.
        current_user: The JWT-authenticated user making the request.
        active_lab: The lab resolved from the ``X-Lab-Id`` header; the new
            venue will be assigned to this lab.
        db: An active async SQLAlchemy session (injected by FastAPI).

    Returns:
        The newly created ``VenueOut`` record with its generated ``venue_id``.
    """
    new_venue = Venue(
        name=venue_data.name,
        type=venue_data.type,
        link=venue_data.link,
        is_ai_recommended=venue_data.is_ai_recommended,
        lab_id=active_lab.lab_id,
    )
    db.add(new_venue)
    await db.commit()
    await db.refresh(new_venue)
    return new_venue


# ---------------------------------------------------------------------------
# Venue request endpoints
# ---------------------------------------------------------------------------

@router.post("/requests", response_model=VenueRequestOut, status_code=201)
async def create_venue_request(
    data: VenueCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Author submits a venue addition request for their lab coordinator to review."""
    member_result = await db.execute(
        select(LabMember.lab_id).where(LabMember.user_id == current_user.user_id).limit(1)
    )
    lab_id = member_result.scalar_one_or_none()
    if not lab_id:
        raise HTTPException(status_code=400, detail="You must be a lab member to request a venue")

    req = VenueRequest(
        lab_id=lab_id,
        requested_by=current_user.user_id,
        name=data.name,
        type=data.type,
        link=data.link,
        is_ai_recommended=data.is_ai_recommended,
        status="pending",
    )
    db.add(req)
    await db.commit()
    await db.refresh(req)

    return VenueRequestOut(
        request_id=req.request_id,
        lab_id=req.lab_id,
        requested_by=req.requested_by,
        requester_name=current_user.full_name,
        requester_email=current_user.email,
        name=req.name,
        type=req.type,
        link=req.link,
        is_ai_recommended=req.is_ai_recommended,
        status=req.status,
        created_at=req.created_at,
    )


@router.get("/requests/lab", response_model=list[VenueRequestOut])
async def list_lab_venue_requests(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """List pending venue requests for the coordinator's lab."""
    dir_result = await db.execute(
        select(LabDirector.lab_id).where(LabDirector.user_id == current_user.user_id).limit(1)
    )
    lab_id = dir_result.scalar_one_or_none()
    if not lab_id:
        raise HTTPException(status_code=403, detail="Only lab coordinators can view venue requests")

    stmt = (
        select(VenueRequest, User.full_name, User.email)
        .outerjoin(User, User.user_id == VenueRequest.requested_by)
        .where(VenueRequest.lab_id == lab_id, VenueRequest.status == "pending")
        .order_by(VenueRequest.created_at.desc())
    )
    rows = (await db.execute(stmt)).all()

    return [
        VenueRequestOut(
            request_id=r.request_id,
            lab_id=r.lab_id,
            requested_by=r.requested_by,
            requester_name=full_name,
            requester_email=email,
            name=r.name,
            type=r.type,
            link=r.link,
            is_ai_recommended=r.is_ai_recommended,
            status=r.status,
            created_at=r.created_at,
        )
        for r, full_name, email in rows
    ]


@router.patch("/requests/{request_id}/approve", response_model=VenueOut)
async def approve_venue_request(
    request_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Approve a venue request: creates the venue and marks the request approved."""
    req_result = await db.execute(
        select(VenueRequest).where(VenueRequest.request_id == request_id)
    )
    req = req_result.scalar_one_or_none()
    if not req:
        raise HTTPException(status_code=404, detail="Venue request not found")

    dir_result = await db.execute(
        select(LabDirector).where(
            LabDirector.user_id == current_user.user_id,
            LabDirector.lab_id == req.lab_id,
        )
    )
    if dir_result.scalar_one_or_none() is None:
        raise HTTPException(status_code=403, detail="Only the lab coordinator can approve venue requests")

    venue = Venue(
        name=req.name,
        type=req.type,
        link=req.link,
        is_ai_recommended=req.is_ai_recommended,
        lab_id=req.lab_id,
    )
    db.add(venue)
    req.status = "approved"
    await db.commit()
    await db.refresh(venue)
    return venue


@router.patch("/requests/{request_id}/reject")
async def reject_venue_request(
    request_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Reject a venue request."""
    req_result = await db.execute(
        select(VenueRequest).where(VenueRequest.request_id == request_id)
    )
    req = req_result.scalar_one_or_none()
    if not req:
        raise HTTPException(status_code=404, detail="Venue request not found")

    dir_result = await db.execute(
        select(LabDirector).where(
            LabDirector.user_id == current_user.user_id,
            LabDirector.lab_id == req.lab_id,
        )
    )
    if dir_result.scalar_one_or_none() is None:
        raise HTTPException(status_code=403, detail="Only the lab coordinator can reject venue requests")

    req.status = "rejected"
    await db.commit()
    return {"detail": "Venue request rejected"}
