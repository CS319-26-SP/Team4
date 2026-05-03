import uuid

import httpx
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
    LabChartsResponse,
    LabMembersList,
    LabPaperOut,
    LabAIReviewSubmissionRequest,
    LabResponse,
    LabInfoUpdate,
    LabSettingsResponse,
    LabSettingsUpdate,
    LabAISettingsResponse,
    LabAISettingsUpdate,
    LabAISettingsTest,
    LabStatsResponse,
    MemberChartsResponse,
    MemberDirectory,
    MemberDirectoryEntry,
    MyLabsList,
    UpdateMemberTypeRequest,
)
from app.core.config import settings
from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.models.lab import Lab
from app.models.user import User

router = APIRouter()


def _agent_error_detail(exc: httpx.HTTPStatusError) -> str:
    try:
        data = exc.response.json()
    except ValueError:
        return exc.response.text or str(exc)
    detail = data.get("detail")
    if isinstance(detail, str):
        return detail
    if isinstance(detail, dict):
        return detail.get("message") or detail.get("detail") or str(detail)
    return str(detail or data)


def _clean_secret(value: str | None) -> str | None:
    cleaned = (value or "").strip()
    return cleaned or None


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


@router.patch("/current/info", response_model=LabResponse)
async def update_lab_info(
    body: LabInfoUpdate,
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    return await service.update_lab_info(
        db, lab,
        name=body.name,
        university=body.university,
        department=body.department,
        research_area=body.research_area,
        website=body.website,
    )


@router.get("/current/directory", response_model=MemberDirectory)
async def get_lab_directory(
    lab: Lab = Depends(get_active_lab),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Return name + email for every lab member — accessible to all members.

    Used by the co-author picker on the paper submission form.
    """
    from sqlalchemy import select
    from app.models.lab import LabDirector, LabMember
    from app.models.user import User as UserModel

    director_id_row = (await db.execute(
        select(LabDirector.user_id).where(LabDirector.lab_id == lab.lab_id)
    )).scalar_one_or_none()

    rows = (
        await db.execute(
            select(UserModel.user_id, UserModel.full_name, UserModel.email, LabMember.member_type)
            .join(LabMember, LabMember.user_id == UserModel.user_id)
            .where(LabMember.lab_id == lab.lab_id)
            .order_by(UserModel.full_name)
        )
    ).all()
    return MemberDirectory(
        members=[
            MemberDirectoryEntry(
                user_id=uid,
                full_name=full_name,
                email=email,
                member_type=member_type,
                is_director=(uid == director_id_row),
            )
            for uid, full_name, email, member_type in rows
        ]
    )


# lab member
@router.get("/current/members", response_model=LabMembersList)
async def list_members(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    members = await service.list_lab_members(db, lab.lab_id)
    return LabMembersList(members=members)


@router.get("/current/papers", response_model=list[LabPaperOut])
async def list_papers(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    return await service.get_lab_papers_detailed(db, lab.lab_id)


@router.get("/current/stats", response_model=LabStatsResponse)
async def get_stats(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    stats = await service.get_lab_stats(db, lab.lab_id)
    return LabStatsResponse(**stats)


@router.get("/current/charts", response_model=LabChartsResponse)
async def get_lab_charts(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    data = await service.get_lab_charts(db, lab.lab_id)
    return LabChartsResponse(**data)


@router.get("/current/members/{user_id}/charts", response_model=MemberChartsResponse)
async def get_member_charts(
    user_id: uuid.UUID,
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    data = await service.get_member_charts(db, lab.lab_id, user_id)
    return MemberChartsResponse(**data)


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
        member_type=body.member_type,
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


@router.patch("/current/members/{user_id}/role", status_code=status.HTTP_200_OK)
async def change_member_role(
    user_id: uuid.UUID,
    body: UpdateMemberTypeRequest,
    lab: Lab = Depends(get_current_director_lab),
    caller: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    if user_id == caller.user_id:
        raise HTTPException(status_code=400, detail="You cannot change your own role")
    if await service.is_user_director(db, user_id=user_id, lab_id=lab.lab_id):
        raise HTTPException(status_code=400, detail="Cannot change the director's role")
    ok = await service.update_member_type(db, lab_id=lab.lab_id, user_id=user_id, member_type=body.member_type)
    if not ok:
        raise HTTPException(status_code=404, detail="Member not found")
    return {"member_type": body.member_type}


@router.get("/current/settings", response_model=LabSettingsResponse)
async def get_settings(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    return await service.get_lab_settings(db, lab.lab_id)


@router.patch("/current/settings", response_model=LabSettingsResponse)
async def update_settings(
    body: LabSettingsUpdate,
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    return await service.update_lab_settings(db, lab.lab_id, body.max_review_count)


@router.get("/current/ai-settings", response_model=LabAISettingsResponse)
async def get_ai_settings(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    return await service.get_lab_ai_settings(db, lab.lab_id)


@router.patch("/current/ai-settings", response_model=LabAISettingsResponse)
async def update_ai_settings(
    body: LabAISettingsUpdate,
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    return await service.update_lab_ai_settings(
        db,
        lab.lab_id,
        provider=body.provider,
        model_name=body.model_name,
        endpoint_url=body.endpoint_url,
        effort=body.effort,
        api_key=body.api_key,
        additional_system_instructions=body.additional_system_instructions,
    )


@router.post("/current/ai-settings/test")
async def test_ai_settings(
    body: LabAISettingsTest,
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    saved = await service.get_lab_ai_settings_for_agent_test(db, lab.lab_id)
    agent_url = f"{settings.overleaf_agent_url}/api/v1/ai/test"
    payload = {
        "ai_settings": {
            "provider": body.provider or saved["provider"],
            "api_key": _clean_secret(body.api_key) or saved["api_key"],
            "endpoint_url": body.endpoint_url or saved["endpoint_url"],
            "model_name": body.model_name or saved["model_name"],
            "effort": body.effort or saved["effort"],
            "additional_system_instructions": (
                body.additional_system_instructions
                if body.additional_system_instructions is not None
                else saved["additional_system_instructions"]
            ),
        }
    }
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(agent_url, json=payload)
            resp.raise_for_status()
            return resp.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=400, detail=_agent_error_detail(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/current/ai-review-submissions")
async def create_ai_review_submission(
    body: LabAIReviewSubmissionRequest,
    lab: Lab = Depends(get_active_lab),
    db: AsyncSession = Depends(get_db_session),
):
    agent_url = f"{settings.overleaf_agent_url}/api/v1/submissions"
    payload = {
        "overleaf_url": body.overleaf_url,
        "add_comments": body.add_comments,
        "advanced_comments": body.advanced_comments,
        "ai_settings": await service.build_agent_ai_settings(db, lab.lab_id),
    }
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(agent_url, json=payload)
            resp.raise_for_status()
            return resp.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=400, detail=_agent_error_detail(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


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
        member_type=invitation.member_type,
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
    accepted = await service.accept_invitation(
        db, invitation=invitation, user_id=user.user_id
    )
    if accepted is None:
        # Lost the race against a concurrent joiner, or the invitation was
        # revoked / expired between the is_usable check and the claim.
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This invitation is no longer usable",
        )
    lab, joined_at = accepted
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
