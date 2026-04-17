import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.labs import service
from app.api.v1.labs.dependencies import get_active_lab, get_current_director_lab
from app.api.v1.labs.schemas import (
    InvitationCreateRequest,
    InvitationPreviewResponse,
    InvitationResponse,
    InvitationsList,
    JoinByCodeRequest,
    JoinByTokenRequest,
    JoinResponse,
    LabMembersList,
    LabResponse,
    LabStatsResponse,
    MyLabsList,
)
from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.models.lab import Lab
from app.models.user import User

router = APIRouter()


# ---------------------------------------------------------------------------
# Lab switching — author can navigate between their labs
# ---------------------------------------------------------------------------
@router.get("/my-labs", response_model=MyLabsList)
async def list_my_labs(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Return all labs the current user is a member of.

    Used by the dashboard lab switcher so an author can go back and
    forward between labs without re-logging.
    """
    labs = await service.list_user_labs(db, user.user_id)
    return MyLabsList(labs=labs)


# ---------------------------------------------------------------------------
# Lab overview / members / stats — director-only per brief §4
# ---------------------------------------------------------------------------
@router.get("/current", response_model=LabResponse)
async def get_current_lab(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    return await service.get_lab_overview(db, lab)


# lab member
@router.get("/current/members", response_model=LabMembersList)
async def list_members(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    members = await service.list_lab_members(db, lab.lab_id)
    return LabMembersList(members=members)


from app.api.v1.auth.papers.router import PaperOut
from sqlalchemy import select
from app.models.paper import Paper

# lab paper presenter
@router.get("/current/papers", response_model=list[PaperOut])
async def list_papers(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    stmt = select(Paper).where(Paper.lab_id == lab.lab_id).order_by(Paper.created_at.desc())
    result = await db.execute(stmt)
    return result.scalars().all()


# papers still awaiting a reviewer (drives the coordinator's "Assign Reviewer" list)
@router.get("/current/papers/unassigned", response_model=list[PaperOut])
async def list_unassigned_papers(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    stmt = (
        select(Paper)
        .where(
            Paper.lab_id == lab.lab_id,
            Paper.is_assigned.is_(False),
            Paper.status != "draft",
        )
        .order_by(Paper.submitted_at.desc().nullslast(), Paper.created_at.desc())
    )
    result = await db.execute(stmt)
    return result.scalars().all()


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


# ---------------------------------------------------------------------------
# Member removal — director-only
# ---------------------------------------------------------------------------
@router.delete(
    "/current/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove_member(
    user_id: uuid.UUID,
    lab: Lab = Depends(get_current_director_lab),
    caller: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    if user_id == caller.user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot remove yourself",
        )
    if await service.is_user_director(db, user_id=user_id, lab_id=lab.lab_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The lab director cannot be removed",
        )
    removed = await service.remove_member(db, lab_id=lab.lab_id, user_id=user_id)
    if not removed:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User is not a member of this lab",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Join flow — any authenticated user (preview is public)
# ---------------------------------------------------------------------------
@router.get("/invitations/preview", response_model=InvitationPreviewResponse)
async def preview_invitation(
    token: str,
    db: AsyncSession = Depends(get_db_session),
):
    """Public preview for the /join?token=... landing page. Never echoes
    the token itself; 404 covers both "no such token" and missing param."""
    invitation = await service.get_invitation_by_token(db, token)
    if invitation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation not found",
        )
    lab = await service.get_lab(db, invitation.lab_id)
    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation not found",
        )
    director = await service.get_director_user(db, lab.lab_id)
    return InvitationPreviewResponse(
        lab_name=lab.name,
        director_name=director.full_name if director else None,
        is_usable=invitation.is_usable,
    )


async def _join_via_invitation(
    db: AsyncSession, invitation, user: User
) -> JoinResponse:
    if invitation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation not found",
        )
    if not invitation.is_usable:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This invitation is no longer usable",
        )
    if await service.is_user_member(
        db, user_id=user.user_id, lab_id=invitation.lab_id
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You are already a member of this lab",
        )
    lab, joined_at = await service.accept_invitation(
        db, invitation=invitation, user_id=user.user_id
    )
    return JoinResponse(lab_id=lab.lab_id, lab_name=lab.name, joined_at=joined_at)


@router.post("/join-by-code", response_model=JoinResponse)
async def join_by_code(
    body: JoinByCodeRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    invitation = await service.get_invitation_by_code(db, body.code)
    return await _join_via_invitation(db, invitation, user)


@router.post("/join-by-token", response_model=JoinResponse)
async def join_by_token(
    body: JoinByTokenRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    invitation = await service.get_invitation_by_token(db, body.token)
    return await _join_via_invitation(db, invitation, user)
