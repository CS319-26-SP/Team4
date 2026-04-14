import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.labs import service
from app.api.v1.labs.dependencies import get_active_lab, get_current_director_lab
from app.api.v1.labs.schemas import (
    InvitationCreateRequest,
    InvitationResponse,
    InvitationsList,
    LabMembersList,
    LabResponse,
    LabStatsResponse,
)
from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.models.lab import Lab
from app.models.user import User

router = APIRouter()


# ---------------------------------------------------------------------------
# Lab overview / members / stats — director-only per brief §4
# ---------------------------------------------------------------------------
@router.get("/current", response_model=LabResponse)
async def get_current_lab(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    return await service.get_lab_overview(db, lab)


@router.get("/current/members", response_model=LabMembersList)
async def list_members(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    members = await service.list_lab_members(db, lab.lab_id)
    return LabMembersList(members=members)


@router.get("/current/stats", response_model=LabStatsResponse)
async def get_stats(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    stats = await service.get_lab_stats(db, lab.lab_id)
    return LabStatsResponse(**stats)


# ---------------------------------------------------------------------------
# Invitations
# ---------------------------------------------------------------------------
@router.get("/current/invitations", response_model=InvitationsList)
async def list_invitations(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    invitations = await service.list_invitations(db, lab.lab_id)
    return InvitationsList(invitations=invitations)


@router.post(
    "/current/invitations",
    response_model=InvitationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_invitation(
    body: InvitationCreateRequest,
    lab: Lab = Depends(get_current_director_lab),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    return await service.create_invitation(
        db,
        lab_id=lab.lab_id,
        created_by=user.user_id,
        max_uses=body.max_uses,
        expires_in_days=body.expires_in_days,
    )


@router.delete(
    "/current/invitations/{invitation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def revoke_invitation(
    invitation_id: uuid.UUID,
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    ok = await service.revoke_invitation(
        db, lab_id=lab.lab_id, invitation_id=invitation_id
    )
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation not found in this lab",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
