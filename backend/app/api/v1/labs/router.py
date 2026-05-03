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
    """Extract a human-readable error message from a failed agent HTTP call.

    The Overleaf agent returns errors as JSON with a ``detail`` field that
    can be either a string or a nested dict. This helper normalizes those
    shapes (and the no-JSON / plain-text fallback) into a single message
    string suitable for surfacing in an HTTPException to the client.

    Args:
        exc: The :class:`httpx.HTTPStatusError` raised by ``raise_for_status``.

    Returns:
        A best-effort error string parsed from the upstream response body.
    """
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
    """Trim whitespace from a secret string, returning None if empty.

    Used to normalize optional API-key inputs from the AI settings UI so
    that empty / whitespace-only fields are treated as "no override".

    Args:
        value: Raw secret value from the request payload, possibly ``None``.

    Returns:
        The trimmed string when non-empty, otherwise ``None``.
    """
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
    """Return the active lab's overview data for the director dashboard.

    Restricted to the lab director (enforced via ``get_current_director_lab``).
    The X-Lab-Id header selects which lab is "current".

    Args:
        lab: Active Lab resolved from the X-Lab-Id header; the caller must
            be its director.
        db: Injected async database session.

    Returns:
        A LabResponse with name, contact info, and aggregated lab metadata.

    Raises:
        HTTPException 403: If the caller is not the director of the lab.
    """
    return await service.get_lab_overview(db, lab)


@router.patch("/current/info", response_model=LabResponse)
async def update_lab_info(
    body: LabInfoUpdate,
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Update the active lab's editable profile fields.

    Director-only. Any field omitted from the payload is left unchanged.

    Args:
        body: LabInfoUpdate payload — name, university, department,
            research area, website (all optional).
        lab: Active Lab resolved from the X-Lab-Id header; the caller must
            be its director.
        db: Injected async database session.

    Returns:
        The updated LabResponse reflecting the new values.

    Raises:
        HTTPException 403: If the caller is not the director of the lab.
    """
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
    """List every member of the active lab with role and workload data.

    Director-only. Powers the "Members" tab on the director dashboard.

    Args:
        lab: Active Lab resolved from the X-Lab-Id header; the caller must
            be its director.
        db: Injected async database session.

    Returns:
        A LabMembersList containing one entry per member.

    Raises:
        HTTPException 403: If the caller is not the director of the lab.
    """
    members = await service.list_lab_members(db, lab.lab_id)
    return LabMembersList(members=members)


@router.get("/current/papers", response_model=list[LabPaperOut])
async def list_papers(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """List every paper in the active lab with reviewer and status detail.

    Director-only. Returns enriched paper rows including assignment counts
    and review state for the director's papers table.

    Args:
        lab: Active Lab resolved from the X-Lab-Id header; the caller must
            be its director.
        db: Injected async database session.

    Returns:
        A list of LabPaperOut entries describing each paper in the lab.

    Raises:
        HTTPException 403: If the caller is not the director of the lab.
    """
    return await service.get_lab_papers_detailed(db, lab.lab_id)


@router.get("/current/stats", response_model=LabStatsResponse)
async def get_stats(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Return aggregate counts (papers, reviews, members) for the active lab.

    Director-only. Backs the headline KPI cards on the director dashboard.

    Args:
        lab: Active Lab resolved from the X-Lab-Id header; the caller must
            be its director.
        db: Injected async database session.

    Returns:
        A LabStatsResponse with the aggregate counts.

    Raises:
        HTTPException 403: If the caller is not the director of the lab.
    """
    stats = await service.get_lab_stats(db, lab.lab_id)
    return LabStatsResponse(**stats)


@router.get("/current/charts", response_model=LabChartsResponse)
async def get_lab_charts(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Return time-series and breakdown data for the lab analytics charts.

    Director-only. Provides submissions-over-time, status breakdowns, and
    other chart-shaped aggregates consumed by the dashboard charts panel.

    Args:
        lab: Active Lab resolved from the X-Lab-Id header; the caller must
            be its director.
        db: Injected async database session.

    Returns:
        A LabChartsResponse holding the chart datasets.

    Raises:
        HTTPException 403: If the caller is not the director of the lab.
    """
    data = await service.get_lab_charts(db, lab.lab_id)
    return LabChartsResponse(**data)


@router.get("/current/members/{user_id}/charts", response_model=MemberChartsResponse)
async def get_member_charts(
    user_id: uuid.UUID,
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Return per-member chart data (submissions, reviews) within the active lab.

    Director-only. Used to render the drill-down view when a director
    clicks a specific member.

    Args:
        user_id: UUID of the lab member whose charts are being requested.
        lab: Active Lab resolved from the X-Lab-Id header; the caller must
            be its director.
        db: Injected async database session.

    Returns:
        A MemberChartsResponse with per-member chart datasets.

    Raises:
        HTTPException 403: If the caller is not the director of the lab.
    """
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
    """List every invitation issued for the active lab.

    Director-only. Includes active, expired, exhausted, and revoked
    invitations so the director can audit usage.

    Args:
        lab: Active Lab resolved from the X-Lab-Id header; the caller must
            be its director.
        db: Injected async database session.

    Returns:
        An InvitationsList wrapping the lab's invitation rows.

    Raises:
        HTTPException 403: If the caller is not the director of the lab.
    """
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
    """Create a new invitation for the active lab and return its code/token.

    Director-only. Generates an 8-character human-friendly code and a
    64-character opaque token; both can be used by recipients to join.
    The director controls expiry, max uses, and the assigned member type.

    Args:
        body: InvitationCreateRequest with ``max_uses``, ``expires_in_days``,
            and ``member_type``.
        lab: Active Lab resolved from the X-Lab-Id header; the caller must
            be its director.
        user: Authenticated User stamped onto the new invitation as creator.
        db: Injected async database session.

    Returns:
        An InvitationResponse with the new code, token, and metadata. HTTP
        status is 201 Created.

    Raises:
        HTTPException 403: If the caller is not the director of the lab.
    """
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
    """Revoke a still-active invitation so it can no longer be used.

    Director-only. Existing memberships created from the invitation are
    untouched; only future redemptions are blocked.

    Args:
        invitation_id: UUID of the invitation to revoke.
        lab: Active Lab resolved from the X-Lab-Id header; the caller must
            be its director.
        db: Injected async database session.

    Returns:
        An empty 204 No Content response on success.

    Raises:
        HTTPException 403: If the caller is not the director of the lab.
        HTTPException 404: If the invitation does not belong to this lab
            or does not exist.
    """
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
    """Remove a member from the active lab (director-only).

    The director cannot remove themselves and cannot remove another lab
    director; both rejections return 400. The user record itself is left
    intact — only their LabMember row is deleted.

    Args:
        user_id: UUID of the member being removed.
        lab: Active Lab resolved from the X-Lab-Id header; the caller must
            be its director.
        caller: Authenticated User issuing the request.
        db: Injected async database session.

    Returns:
        An empty 204 No Content response on success.

    Raises:
        HTTPException 400: If attempting to remove oneself or a lab director.
        HTTPException 403: If the caller is not the director of the lab.
        HTTPException 404: If the user is not a member of this lab.
    """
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
    """Change the member_type (e.g. author/reviewer/guest) of a lab member.

    Director-only. The director cannot change their own role here, and the
    role of another director cannot be modified through this endpoint.

    Args:
        user_id: UUID of the member whose role is being changed.
        body: UpdateMemberTypeRequest carrying the new ``member_type``.
        lab: Active Lab resolved from the X-Lab-Id header; the caller must
            be its director.
        caller: Authenticated User issuing the request.
        db: Injected async database session.

    Returns:
        A small dict ``{"member_type": <new_type>}`` confirming the update.

    Raises:
        HTTPException 400: If attempting to change own role or a director's
            role.
        HTTPException 403: If the caller is not the director of the lab.
        HTTPException 404: If the user is not a member of this lab.
    """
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
    """Return the active lab's general settings (e.g. max review count).

    Director-only.

    Args:
        lab: Active Lab resolved from the X-Lab-Id header; the caller must
            be its director.
        db: Injected async database session.

    Returns:
        A LabSettingsResponse with the current setting values.

    Raises:
        HTTPException 403: If the caller is not the director of the lab.
    """
    return await service.get_lab_settings(db, lab.lab_id)


@router.patch("/current/settings", response_model=LabSettingsResponse)
async def update_settings(
    body: LabSettingsUpdate,
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Update the active lab's general settings.

    Director-only. Currently exposes ``max_review_count`` — the cap on
    reviewer assignments per paper.

    Args:
        body: LabSettingsUpdate carrying the new values.
        lab: Active Lab resolved from the X-Lab-Id header; the caller must
            be its director.
        db: Injected async database session.

    Returns:
        The updated LabSettingsResponse.

    Raises:
        HTTPException 403: If the caller is not the director of the lab.
    """
    return await service.update_lab_settings(db, lab.lab_id, body.max_review_count)


@router.get("/current/ai-settings", response_model=LabAISettingsResponse)
async def get_ai_settings(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Return the lab's AI provider configuration for the Overleaf agent.

    Director-only. Exposes provider, model, endpoint, and effort fields;
    the API key is masked in responses by the service layer.

    Args:
        lab: Active Lab resolved from the X-Lab-Id header; the caller must
            be its director.
        db: Injected async database session.

    Returns:
        A LabAISettingsResponse with the lab's AI configuration.

    Raises:
        HTTPException 403: If the caller is not the director of the lab.
    """
    return await service.get_lab_ai_settings(db, lab.lab_id)


@router.patch("/current/ai-settings", response_model=LabAISettingsResponse)
async def update_ai_settings(
    body: LabAISettingsUpdate,
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Update the lab's AI provider configuration.

    Director-only. Any field omitted from the payload is left unchanged.
    The API key, if supplied, replaces the previous value (an empty string
    clears it).

    Args:
        body: LabAISettingsUpdate with provider, model_name, endpoint_url,
            effort, api_key, and additional_system_instructions fields.
        lab: Active Lab resolved from the X-Lab-Id header; the caller must
            be its director.
        db: Injected async database session.

    Returns:
        The updated LabAISettingsResponse.

    Raises:
        HTTPException 403: If the caller is not the director of the lab.
    """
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
    """Test an AI configuration by proxying to the Overleaf agent's test endpoint.

    Director-only. Allows the director to validate provider credentials
    and model availability before persisting them. Any field present on
    the payload overrides the saved value for the test only — nothing is
    written to the database. Errors from the upstream agent are surfaced
    as HTTP 400 with the agent's error message.

    Args:
        body: LabAISettingsTest with optional overrides for provider,
            api_key, endpoint_url, model_name, effort, and instructions.
        lab: Active Lab resolved from the X-Lab-Id header; the caller must
            be its director.
        db: Injected async database session.

    Returns:
        The JSON body returned by the Overleaf agent's test endpoint.

    Raises:
        HTTPException 400: If the agent reports a configuration error or
            the HTTP call to the agent fails.
        HTTPException 403: If the caller is not the director of the lab.
    """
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
    """Forward an Overleaf URL to the agent and start an AI review job.

    Available to any active lab member (not just directors). Builds the
    AI-settings payload from the lab's saved configuration so the agent
    knows which provider to use, then proxies the request to the agent's
    ``POST /submissions`` endpoint and returns its job-tracking response
    verbatim.

    Args:
        body: LabAIReviewSubmissionRequest with ``overleaf_url``,
            ``add_comments``, and ``advanced_comments``.
        lab: Active Lab resolved from the X-Lab-Id header; caller must be
            a member.
        db: Injected async database session.

    Returns:
        The agent's job descriptor JSON (typically containing ``job_id``).

    Raises:
        HTTPException 400: If the agent rejects the submission or the
            HTTP call fails.
    """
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
    """Validate an invitation and atomically attach the user to the lab.

    Shared backend for both the join-by-code and join-by-token endpoints.
    Performs a usability check, rejects re-joining, and then attempts to
    claim the invitation in a way that's safe against concurrent joiners
    (the service layer guards against the race).

    Args:
        db: Async database session.
        invitation: The LabInvitation row resolved by the caller, or
            ``None`` when the supplied code/token did not match.
        user: Authenticated User attempting to join.

    Returns:
        A JoinResponse with the lab id, name, and joined-at timestamp.

    Raises:
        HTTPException 404: If ``invitation`` is None.
        HTTPException 410: If the invitation is no longer usable (revoked,
            expired, or exhausted), including the case where another
            joiner won the race for the last seat.
        HTTPException 409: If the user is already a member of this lab.
    """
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
    """Join a lab using the 8-character invitation code from the director.

    Args:
        body: JoinByCodeRequest carrying the invitation code.
        user: Authenticated User attempting to join.
        db: Injected async database session.

    Returns:
        A JoinResponse with the lab id, name, and joined-at timestamp.

    Raises:
        HTTPException 404: If no invitation matches the code.
        HTTPException 410: If the invitation is no longer usable.
        HTTPException 409: If the user is already a member of the lab.
    """
    invitation = await service.get_invitation_by_code(db, body.code)
    return await _join_via_invitation(db, invitation, user)


@router.post("/join-by-token", response_model=JoinResponse)
async def join_by_token(
    body: JoinByTokenRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Join a lab using the 64-character invitation token from a share link.

    Args:
        body: JoinByTokenRequest carrying the opaque invitation token.
        user: Authenticated User attempting to join.
        db: Injected async database session.

    Returns:
        A JoinResponse with the lab id, name, and joined-at timestamp.

    Raises:
        HTTPException 404: If no invitation matches the token.
        HTTPException 410: If the invitation is no longer usable.
        HTTPException 409: If the user is already a member of the lab.
    """
    invitation = await service.get_invitation_by_token(db, body.token)
    return await _join_via_invitation(db, invitation, user)
