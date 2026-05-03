import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.admin import service
from app.api.v1.admin.dependencies import get_admin_session
from app.api.v1.admin.schemas import (
    AdminLoginRequest,
    AdminTokenResponse,
    DeclineRequest,
    LabRequestResponse,
    LabSummaryResponse,
    MessageResponse,
)
from app.core.config import settings
from app.core.db import get_db_session
from app.core.security import create_access_token, verify_password
from app.models.lab import Lab
from app.models.user import User

router = APIRouter()


@router.post("/login", response_model=AdminTokenResponse)
async def admin_login(body: AdminLoginRequest):
    """Authenticate against the bcrypt hash stored in ADMIN_PASSWORD_HASH.

    Returns a short-lived JWT carrying ``admin_session: true``. There is no
    DB user record for the admin — this token is the entire session.
    """
    if not settings.admin_password_hash:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Admin access is not configured on this server",
        )
    if not verify_password(body.password, settings.admin_password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid admin password",
        )
    token = create_access_token(
        data={"sub": "admin", "admin_session": True},
        expires_delta=timedelta(minutes=settings.admin_session_expire_minutes),
    )
    return AdminTokenResponse(
        access_token=token,
        expires_in_minutes=settings.admin_session_expire_minutes,
    )


@router.get("/lab-requests", response_model=list[LabRequestResponse])
async def list_lab_requests(
    status_filter: str | None = "pending",
    _admin: dict = Depends(get_admin_session),
    db: AsyncSession = Depends(get_db_session),
):
    """List lab requests. Defaults to pending; pass ``?status_filter=all``
    to fetch every row, or e.g. ``approved`` / ``declined``."""
    filter_value = None if status_filter in (None, "all") else status_filter
    rows = await service.list_lab_requests(db, status=filter_value)
    return rows


@router.post(
    "/lab-requests/{request_id}/approve",
    response_model=MessageResponse,
)
async def approve_lab_request(
    request_id: uuid.UUID,
    _admin: dict = Depends(get_admin_session),
    db: AsyncSession = Depends(get_db_session),
):
    """Approve a pending lab request and provision the new User + Lab atomically.

    Re-checks email and lab-name uniqueness at decision time to defend
    against a duplicate user or lab having been created between submission
    and approval. On success, materializes the request into a real User,
    Lab, LabMember, and LabDirector row and dispatches a verification email
    to the new coordinator.

    Args:
        request_id: UUID of the pending LabRequest to approve.
        _admin: Admin-session payload from the bearer token; presence
            enforces admin auth.
        db: Injected async database session.

    Returns:
        A MessageResponse confirming approval and that the coordinator has
        been notified.

    Raises:
        HTTPException 404: If no LabRequest matches the request_id.
        HTTPException 409: If the request is no longer pending, or if a
            User with the request's email or a Lab with the requested name
            now already exists.
    """
    req = await service.get_lab_request(db, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Lab request not found")
    if req.status != "pending":
        raise HTTPException(
            status_code=409,
            detail=f"Lab request is already {req.status}",
        )

    # Re-check uniqueness at decision time — someone else may have grabbed
    # the email or lab name between submission and approval.
    existing_user = await db.execute(select(User).where(User.email == req.email))
    if existing_user.scalar_one_or_none():
        raise HTTPException(
            status_code=409,
            detail="A user with this email already exists. Decline this request instead.",
        )
    existing_lab = await db.execute(select(Lab).where(Lab.name == req.lab_name))
    if existing_lab.scalar_one_or_none():
        raise HTTPException(
            status_code=409,
            detail="A lab with this name already exists. Decline this request instead.",
        )

    await service.approve_lab_request(db, req)
    return MessageResponse(detail="Lab request approved. Coordinator notified to verify email.")


@router.post(
    "/lab-requests/{request_id}/decline",
    response_model=MessageResponse,
)
async def decline_lab_request(
    request_id: uuid.UUID,
    body: DeclineRequest,
    _admin: dict = Depends(get_admin_session),
    db: AsyncSession = Depends(get_db_session),
):
    """Decline a pending lab request and persist the optional reason.

    Sets the request's status to "declined" and stores the supplied
    ``reason`` (if any) on the row for the audit trail. No User or Lab is
    created.

    Args:
        request_id: UUID of the pending LabRequest to decline.
        body: Payload with an optional human-readable rejection reason.
        _admin: Admin-session payload from the bearer token; presence
            enforces admin auth.
        db: Injected async database session.

    Returns:
        A MessageResponse confirming the request was declined.

    Raises:
        HTTPException 404: If no LabRequest matches the request_id.
        HTTPException 409: If the request is no longer pending (already
            approved or declined).
    """
    req = await service.get_lab_request(db, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Lab request not found")
    if req.status != "pending":
        raise HTTPException(
            status_code=409,
            detail=f"Lab request is already {req.status}",
        )
    await service.decline_lab_request(db, req, body.reason)
    return MessageResponse(detail="Lab request declined.")


@router.get("/labs", response_model=list[LabSummaryResponse])
async def list_labs(
    _admin: dict = Depends(get_admin_session),
    db: AsyncSession = Depends(get_db_session),
):
    """List every lab in the system with its director and member/paper counts."""
    return await service.list_labs_with_stats(db)


@router.delete("/labs/{lab_id}", response_model=MessageResponse)
async def delete_lab(
    lab_id: uuid.UUID,
    _admin: dict = Depends(get_admin_session),
    db: AsyncSession = Depends(get_db_session),
):
    """Hard-delete a lab and cascade everything inside (papers, assignments,
    reviews, members, directors, invitations, venues, etc.).

    Intended for situations where the lab coordinator has lost access to
    their account and the lab needs to be removed wholesale.
    """
    lab = await service.get_lab(db, lab_id)
    if lab is None:
        raise HTTPException(status_code=404, detail="Lab not found")
    await service.delete_lab_cascade(db, lab)
    return MessageResponse(detail=f'Lab "{lab.name}" and all its data deleted.')
